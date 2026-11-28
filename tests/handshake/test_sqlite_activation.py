import os
import sys
import signal
import sqlite3
import tempfile
import subprocess
import unittest

from pathlib import Path


SID = "a" * 64
HID = "b" * 64
BINDING = "c" * 128

# Public synthetic placeholders, not real keys.
WRAPPED = b"W" * 94
M4 = b"M" * 76

SCHEMA = """
CREATE TABLE intent (
    hid TEXT PRIMARY KEY,
    sid TEXT UNIQUE NOT NULL,
    binding TEXT NOT NULL,
    state TEXT NOT NULL
        CHECK(state IN ('PENDING','COMMITTED','ABORTED'))
);

CREATE TABLE replay (
    hid TEXT PRIMARY KEY,
    state TEXT NOT NULL
        CHECK(state IN ('RESERVED','CONSUMED','ABORTED'))
);

CREATE TABLE session (
    sid TEXT PRIMARY KEY,
    hid TEXT UNIQUE NOT NULL REFERENCES intent(hid),
    binding TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('I','R'))
);

CREATE TABLE wrapped_keys (
    sid TEXT PRIMARY KEY REFERENCES session(sid),
    blob BLOB NOT NULL CHECK(length(blob)=94)
);

CREATE TABLE outgoing (
    sid TEXT PRIMARY KEY REFERENCES session(sid),
    next_counter INTEGER NOT NULL CHECK(next_counter>=0)
);

CREATE TABLE incoming (
    sid TEXT PRIMARY KEY REFERENCES session(sid),
    last_counter INTEGER CHECK(last_counter>=0)
);

CREATE TABLE completion (
    sid TEXT PRIMARY KEY REFERENCES session(sid),
    response BLOB NOT NULL CHECK(length(response)=76)
);
"""

TABLES = (
    "session",
    "wrapped_keys",
    "outgoing",
    "incoming",
    "completion"
)


def connect(path, mode):
    db = sqlite3.connect(
        path,
        isolation_level=None,
        timeout=5
    )

    db.execute("PRAGMA foreign_keys=ON")

    actual = db.execute(
        f"PRAGMA journal_mode={mode}"
    ).fetchone()[0]

    assert actual.upper() == mode

    db.execute("PRAGMA synchronous=FULL")

    assert db.execute(
        "PRAGMA synchronous"
    ).fetchone()[0] == 2

    return db


def prepare(path, mode):
    db = connect(path, mode)

    try:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")

        db.execute(
            "INSERT INTO intent VALUES (?,?,?,'PENDING')",
            (HID, SID, BINDING)
        )

        db.execute(
            "INSERT INTO replay VALUES (?,'RESERVED')",
            (HID,)
        )

        db.execute("COMMIT")
    finally:
        db.close()


class InjectedFailure(Exception):
    pass


def install(db, role, crash_point=None, kind=None):

    def checkpoint(name):
        if name != crash_point:
            return

        if kind == "kill":
            os.kill(os.getpid(), signal.SIGKILL)

        if kind == "exception":
            raise InjectedFailure(name)

    try:
        db.execute("BEGIN IMMEDIATE")

        checkpoint("BEGIN")

        intent = db.execute(
            "SELECT sid,binding,state FROM intent WHERE hid=?",
            (HID,)
        ).fetchone()

        replay = db.execute(
            "SELECT state FROM replay WHERE hid=?",
            (HID,)
        ).fetchone()

        if intent != (SID, BINDING, "PENDING"):
            raise ValueError("Invalid installation intent")

        if replay != ("RESERVED",):
            raise ValueError("Invalid replay reservation")

        db.execute(
            "INSERT INTO session VALUES (?,?,?,?)",
            (SID, HID, BINDING, role)
        )

        checkpoint("SESSION")

        db.execute(
            "INSERT INTO wrapped_keys VALUES (?,?)",
            (SID, WRAPPED)
        )

        checkpoint("KEYS")

        db.execute(
            "INSERT INTO outgoing VALUES (?,0)",
            (SID,)
        )

        checkpoint("OUTGOING")

        db.execute(
            "INSERT INTO incoming VALUES (?,NULL)",
            (SID,)
        )

        checkpoint("INCOMING")

        if role == "R":
            db.execute(
                "INSERT INTO completion VALUES (?,?)",
                (SID, M4)
            )

        checkpoint("COMPLETION")

        changed = db.execute(
            """UPDATE replay SET state='CONSUMED'
               WHERE hid=? AND state='RESERVED'""",
            (HID,)
        ).rowcount

        if changed != 1:
            raise ValueError("Replay consumption failed")

        checkpoint("REPLAY")

        changed = db.execute(
            """UPDATE intent SET state='COMMITTED'
               WHERE hid=? AND state='PENDING'""",
            (HID,)
        ).rowcount

        if changed != 1:
            raise ValueError("Intent transition failed")

        checkpoint("INTENT")

        db.execute("COMMIT")

        checkpoint("AFTER_COMMIT")

    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def reconcile(db, role, trust=True, key_available=True):
    # One consistent read snapshot.
    db.execute("BEGIN")

    try:
        intent = db.execute(
            "SELECT sid,binding,state FROM intent WHERE hid=?",
            (HID,)
        ).fetchone()

        replay = db.execute(
            "SELECT state FROM replay WHERE hid=?",
            (HID,)
        ).fetchone()

        session = db.execute(
            "SELECT hid,binding,role FROM session WHERE sid=?",
            (SID,)
        ).fetchone()

        keys = db.execute(
            "SELECT blob FROM wrapped_keys WHERE sid=?",
            (SID,)
        ).fetchone()

        outgoing = db.execute(
            "SELECT next_counter FROM outgoing WHERE sid=?",
            (SID,)
        ).fetchone()

        incoming = db.execute(
            "SELECT last_counter FROM incoming WHERE sid=?",
            (SID,)
        ).fetchone()

        completion = db.execute(
            "SELECT response FROM completion WHERE sid=?",
            (SID,)
        ).fetchone()

        records = (
            session, keys, outgoing, incoming, completion
        )

        if (
            intent == (SID, BINDING, "PENDING")
            and replay == ("RESERVED",)
            and all(r is None for r in records)
        ):
            return "ABORT_REQUIRED"

        if (
            intent == (SID, BINDING, "ABORTED")
            and replay == ("ABORTED",)
            and all(r is None for r in records)
        ):
            return "ABORTED"

        if not all((
            intent == (SID, BINDING, "COMMITTED"),
            replay == ("CONSUMED",),
            session == (HID, BINDING, role),
            keys == (WRAPPED,),
            outgoing is not None,
            incoming is not None,
            completion == (
                (M4,) if role == "R" else None
            ),
            trust,
            key_available
        )):
            return "BLOCKED"

        return "ESTABLISHED"

    finally:
        db.execute("COMMIT")


def finalize_abort(db):
    db.execute("BEGIN IMMEDIATE")

    try:
        for table in TABLES:
            exists = db.execute(
                f"SELECT 1 FROM {table} WHERE sid=?",
                (SID,)
            ).fetchone()

            if exists:
                raise ValueError("Installation exists")

        changed = db.execute(
            """UPDATE intent SET state='ABORTED'
               WHERE hid=? AND state='PENDING'""",
            (HID,)
        ).rowcount

        if changed != 1:
            raise ValueError("Invalid abort intent")

        changed = db.execute(
            """UPDATE replay SET state='ABORTED'
               WHERE hid=? AND state='RESERVED'""",
            (HID,)
        ).rowcount

        if changed != 1:
            raise ValueError("Invalid abort reservation")

        db.execute("COMMIT")

    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def release_m4(db, role, trust=True, key_available=True):
    if role != "R":
        return None

    if reconcile(
        db, role, trust, key_available
    ) != "ESTABLISHED":
        return None

    return db.execute(
        "SELECT response FROM completion WHERE sid=?",
        (SID,)
    ).fetchone()[0]


POINTS = (
    "BEGIN",
    "SESSION",
    "KEYS",
    "OUTGOING",
    "INCOMING",
    "COMPLETION",
    "REPLAY",
    "INTENT",
    "AFTER_COMMIT"
)


class ActivationTests(unittest.TestCase):

    def assert_integrity(self, db):
        self.assertEqual(
            db.execute(
                "PRAGMA integrity_check"
            ).fetchall(),
            [("ok",)]
        )

        self.assertEqual(
            db.execute(
                "PRAGMA foreign_key_check"
            ).fetchall(),
            []
        )

    def assert_absent(self, db, role):
        self.assert_integrity(db)

        for table in TABLES:
            self.assertEqual(
                db.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0],
                0
            )

        self.assertEqual(
            reconcile(db, role),
            "ABORT_REQUIRED"
        )

        self.assertIsNone(release_m4(db, role))

        finalize_abort(db)

        self.assertEqual(
            reconcile(db, role),
            "ABORTED"
        )

        with self.assertRaises(ValueError):
            install(db, role)

    def assert_complete(self, db, role):
        self.assert_integrity(db)

        self.assertEqual(
            reconcile(db, role),
            "ESTABLISHED"
        )

        self.assertEqual(
            release_m4(db, role),
            M4 if role == "R" else None
        )

        for table in TABLES:
            expected = (
                0 if table == "completion"
                and role == "I" else 1
            )

            self.assertEqual(
                db.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0],
                expected
            )

    def run_failure_case(self, mode, role, point, kind):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "activation.db"

            prepare(path, mode)

            if kind == "kill":
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--worker",
                        str(path),
                        mode,
                        role,
                        point
                    ],
                    capture_output=True,
                    timeout=15
                )

                self.assertEqual(
                    result.returncode,
                    -signal.SIGKILL,
                    result.stderr.decode(errors="replace")
                )

            else:
                db = connect(path, mode)

                try:
                    with self.assertRaises(InjectedFailure):
                        install(db, role, point, kind)
                finally:
                    db.close()

            db = connect(path, mode)

            try:
                if point == "AFTER_COMMIT":
                    self.assert_complete(db, role)
                else:
                    self.assert_absent(db, role)
            finally:
                db.close()

    def test_exception_injection(self):
        for mode in ("DELETE", "WAL"):
            for role in ("I", "R"):
                for point in POINTS:
                    with self.subTest(
                        mode=mode, role=role, point=point
                    ):
                        self.run_failure_case(
                            mode, role, point, "exception"
                        )

    def test_process_crash_injection(self):
        for mode in ("DELETE", "WAL"):
            for role in ("I", "R"):
                for point in POINTS:
                    with self.subTest(
                        mode=mode, role=role, point=point
                    ):
                        self.run_failure_case(
                            mode, role, point, "kill"
                        )

    def test_duplicate_and_counter_preservation(self):
        for mode in ("DELETE", "WAL"):
            for role in ("I", "R"):
                with self.subTest(mode=mode, role=role):
                    with tempfile.TemporaryDirectory() as d:
                        path = Path(d) / "activation.db"
                        prepare(path, mode)

                        db = connect(path, mode)

                        try:
                            install(db, role)

                            db.execute(
                                "UPDATE outgoing SET next_counter=47"
                            )

                            db.execute(
                                "UPDATE incoming SET last_counter=31"
                            )
                        finally:
                            db.close()

                        db = connect(path, mode)

                        try:
                            with self.assertRaises(ValueError):
                                install(db, role)

                            self.assert_complete(db, role)

                            self.assertEqual(
                                db.execute(
                                    "SELECT next_counter FROM outgoing"
                                ).fetchone(),
                                (47,)
                            )

                            self.assertEqual(
                                db.execute(
                                    "SELECT last_counter FROM incoming"
                                ).fetchone(),
                                (31,)
                            )
                        finally:
                            db.close()

    def test_missing_and_conflicting_records(self):
        mutations = (
            "DELETE FROM wrapped_keys",
            "DELETE FROM outgoing",
            "DELETE FROM incoming",
            "DELETE FROM completion",
            "UPDATE session SET binding='wrong'",
            "UPDATE replay SET state='RESERVED'",
            "UPDATE intent SET state='PENDING'",
            "UPDATE wrapped_keys SET blob=zeroblob(94)"
        )

        for mode in ("DELETE", "WAL"):
            for mutation in mutations:
                with self.subTest(mode=mode, mutation=mutation):
                    with tempfile.TemporaryDirectory() as d:
                        path = Path(d) / "activation.db"
                        prepare(path, mode)

                        db = connect(path, mode)

                        try:
                            install(db, "R")
                            db.execute(mutation)

                            self.assertEqual(
                                reconcile(db, "R"),
                                "BLOCKED"
                            )

                            self.assertIsNone(
                                release_m4(db, "R")
                            )
                        finally:
                            db.close()

    def test_current_policy_gate(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode):
                with tempfile.TemporaryDirectory() as d:
                    path = Path(d) / "activation.db"
                    prepare(path, mode)

                    db = connect(path, mode)

                    try:
                        install(db, "R")

                        for trust, key in (
                            (False, False),
                            (False, True),
                            (True, False),
                            (True, True)
                        ):
                            expected = (
                                "ESTABLISHED"
                                if trust and key
                                else "BLOCKED"
                            )

                            self.assertEqual(
                                reconcile(db, "R", trust, key),
                                expected
                            )

                            self.assertEqual(
                                release_m4(db, "R", trust, key),
                                M4 if trust and key else None
                            )
                    finally:
                        db.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        _, _, path, mode, role, point = sys.argv

        db = connect(path, mode)

        try:
            install(db, role, point, "kill")
        finally:
            db.close()

        raise RuntimeError("Crash checkpoint not reached")

    unittest.main(verbosity=2)
