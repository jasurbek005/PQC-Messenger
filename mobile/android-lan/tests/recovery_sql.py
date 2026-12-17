"""Execute the Android migration and journal DAO SQL in disposable SQLite files."""
from pathlib import Path
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

DATA = (Path(__file__).resolve().parents[3] /
        "android/app/src/main/java/com/example/pqcmessenger/data")
migration = (DATA / "migration/Migrations.kt").read_text()
queries = (DATA / "SessionJournal.kt").read_text()
sql = {name: text for text, name in re.findall(
    r'@Query\(("""[\s\S]*?"""|"[^"]*")\)\s+(?:suspend )?fun (\w+)', queries)}
sql = {name: text.strip('"') for name, text in sql.items()}


def create_table(db, name):
    statement = next(s for s in re.findall(r'db.execSQL\("""([\s\S]*?)"""', migration)
                     if "CREATE TABLE" in s and name in s)
    db.execute(statement)


def setup(db):
    for table in ("outgoing_counters", "replay_states"):
        create_table(db, table)
    db.execute("INSERT INTO outgoing_counters VALUES ('legacy', 19)")
    db.execute("INSERT INTO replay_states VALUES ('pqch1:used', 9223372036854775807)")
    db.execute("PRAGMA user_version = 4")
    db.commit()
    create_table(db, "pqcm_sessions")
    db.execute("PRAGMA user_version = 5")
    for sid in ("pending", "installed"):
        db.execute("INSERT INTO outgoing_counters VALUES (?,0)", (sid,))
        db.execute("INSERT INTO replay_states VALUES (?,-1)", (sid,))
        db.execute("INSERT INTO pqcm_sessions VALUES (?,'INSTALLING')", (sid,))
    if db.execute(sql["finish"], {"id": "installed"}).rowcount != 1:
        raise AssertionError("install")
    db.execute("UPDATE outgoing_counters SET nextCounter=9 WHERE sessionId='installed'")
    db.execute("UPDATE replay_states SET lastCounter=4 WHERE sessionId='installed'")
    db.commit()


def sweep(db, crash=None):
    db.execute("BEGIN IMMEDIATE")
    if db.execute(sql["invalidRows"]).fetchone()[0]:
        db.rollback()
        raise ValueError("Invalid journal")
    a = db.execute(sql["abortInterrupted"]).rowcount
    if crash == "between":
        os._exit(21)
    b = db.execute(sql["retirePrevious"]).rowcount
    db.commit()
    if crash == "after":
        os._exit(22)
    return a, b


class RecoverySQL(unittest.TestCase):
    def test_crash_and_retry(self):
        for mode in ("WAL", "DELETE"):
            for stage in ("between", "after"):
                with self.subTest(mode=mode, stage=stage), tempfile.TemporaryDirectory() as tmp:
                    path = str(Path(tmp) / "demo.db")
                    db = sqlite3.connect(path)
                    self.assertEqual(db.execute("PRAGMA journal_mode=" + mode).fetchone()[0], mode.lower())
                    setup(db)
                    db.close()
                    result = subprocess.run([sys.executable, "-B", __file__, path, stage], timeout=15)
                    self.assertEqual(result.returncode, 21 if stage == "between" else 22)
                    db = sqlite3.connect(path)
                    try:
                        self.assertEqual(sweep(db), (1, 1) if stage == "between" else (0, 0))
                        self.assertEqual(sweep(db), (0, 0))
                        self.assertEqual(dict(db.execute("SELECT * FROM pqcm_sessions")),
                                         {"pending": "ABORTED", "installed": "RETIRED"})
                        self.assertEqual(db.execute(sql["finish"], {"id": "pending"}).rowcount, 0)
                        self.assertEqual(dict(db.execute("SELECT * FROM outgoing_counters")),
                                         {"pending": 0, "installed": 9, "legacy": 19})
                        self.assertEqual(dict(db.execute("SELECT * FROM replay_states")),
                                         {"pending": -1, "installed": 4, "pqch1:used": 2**63-1})
                    finally:
                        db.close()

    def test_inconsistency_blocks_entire_sweep(self):
        for mutation in ("DELETE FROM replay_states WHERE sessionId='installed'",
                         "UPDATE outgoing_counters SET nextCounter=2 WHERE sessionId='pending'",
                         "UPDATE pqcm_sessions SET phase='UNKNOWN' WHERE sessionId='installed'"):
            db = sqlite3.connect(":memory:")
            try:
                setup(db)
                db.execute(mutation)
                db.commit()
                before = list(db.execute("SELECT * FROM pqcm_sessions"))
                with self.assertRaises(ValueError):
                    sweep(db)
                self.assertEqual(before, list(db.execute("SELECT * FROM pqcm_sessions")))
            finally:
                db.close()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[2] in ("between", "after"):
        sweep(sqlite3.connect(sys.argv[1]), sys.argv[2])
    else:
        unittest.main()
