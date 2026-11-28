import sqlite3
import tempfile
import threading
import unittest

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


MODES = ("DELETE", "WAL")
ROUNDS = 50
TIMEOUT = 10


@contextmanager
def connection(path):
    db = sqlite3.connect(
        path,
        timeout=TIMEOUT,
        isolation_level=None
    )

    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        yield db
    finally:
        db.close()


class Store:

    def __init__(self, path, mode):
        self.path = path

        with connection(path) as db:
            actual = db.execute(
                f"PRAGMA journal_mode={mode}"
            ).fetchone()[0]

            assert actual.upper() == mode

            db.executescript("""
                CREATE TABLE trust (
                    peer TEXT PRIMARY KEY,
                    revision INTEGER NOT NULL,
                    trusted INTEGER NOT NULL
                        CHECK(trusted IN (0,1))
                );

                CREATE TABLE session (
                    sid TEXT PRIMARY KEY,
                    peer TEXT NOT NULL
                        REFERENCES trust(peer),
                    revision INTEGER NOT NULL,
                    state TEXT NOT NULL
                        CHECK(state IN (
                            'ACTIVE',
                            'REVOKED'
                        ))
                );

                INSERT INTO trust
                VALUES ('peer-A', 1, 1);

                INSERT INTO trust
                VALUES ('peer-B', 1, 1);
            """)

    def install(
        self,
        sid,
        peer,
        revision,
        entered=None,
        release=None
    ):
        with connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")

            try:
                row = db.execute(
                    """
                    SELECT revision, trusted
                    FROM trust
                    WHERE peer=?
                    """,
                    (peer,)
                ).fetchone()

                if row != (revision, 1):
                    db.execute("ROLLBACK")
                    return False

                if entered is not None:
                    entered.set()

                if release is not None:
                    if not release.wait(TIMEOUT):
                        raise TimeoutError(
                            "installation release"
                        )

                db.execute(
                    """
                    INSERT INTO session
                    VALUES (?, ?, ?, 'ACTIVE')
                    """,
                    (sid, peer, revision)
                )

                db.execute("COMMIT")
                return True

            except sqlite3.IntegrityError:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                return False

            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def revoke(
        self,
        peer,
        entered=None,
        release=None
    ):
        with connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")

            try:
                cursor = db.execute(
                    """
                    UPDATE trust
                    SET revision=revision+1,
                        trusted=0
                    WHERE peer=?
                    """,
                    (peer,)
                )

                if cursor.rowcount != 1:
                    db.execute("ROLLBACK")
                    return False

                db.execute(
                    """
                    UPDATE session
                    SET state='REVOKED'
                    WHERE peer=?
                    """,
                    (peer,)
                )

                if entered is not None:
                    entered.set()

                if release is not None:
                    if not release.wait(TIMEOUT):
                        raise TimeoutError(
                            "revocation release"
                        )

                db.execute("COMMIT")
                return True

            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def retrust(self, peer):
        with connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")

            try:
                cursor = db.execute(
                    """
                    UPDATE trust
                    SET revision=revision+1,
                        trusted=1
                    WHERE peer=?
                      AND trusted=0
                    """,
                    (peer,)
                )

                if cursor.rowcount != 1:
                    db.execute("ROLLBACK")
                    return False

                db.execute("COMMIT")
                return True

            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def admitted(self, sid):
        with connection(self.path) as db:
            row = db.execute(
                """
                SELECT 1
                FROM session AS s
                JOIN trust AS t
                    ON t.peer=s.peer
                WHERE s.sid=?
                  AND s.state='ACTIVE'
                  AND t.trusted=1
                  AND s.revision=t.revision
                """,
                (sid,)
            ).fetchone()

            return row is not None

    def sessions(self):
        with connection(self.path) as db:
            return db.execute(
                """
                SELECT sid, peer, revision, state
                FROM session
                ORDER BY sid
                """
            ).fetchall()

    def integrity(self):
        with connection(self.path) as db:
            integrity = db.execute(
                "PRAGMA integrity_check"
            ).fetchall()

            foreign_keys = db.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            return (
                integrity == [("ok",)]
                and foreign_keys == []
            )


class TrustTransactionTests(unittest.TestCase):

    @contextmanager
    def store(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "trust.db")
            yield Store(path, mode)

    def test_revocation_before_installation(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                with self.store(mode) as s:
                    self.assertTrue(
                        s.revoke("peer-A")
                    )

                    self.assertFalse(
                        s.install("sid-A", "peer-A", 1)
                    )

                    self.assertFalse(
                        s.admitted("sid-A")
                    )

                    self.assertEqual(s.sessions(), [])
                    self.assertTrue(s.integrity())

    def test_installation_before_revocation(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                with self.store(mode) as s:
                    self.assertTrue(
                        s.install("sid-A", "peer-A", 1)
                    )

                    self.assertTrue(
                        s.admitted("sid-A")
                    )

                    self.assertTrue(
                        s.revoke("peer-A")
                    )

                    self.assertFalse(
                        s.admitted("sid-A")
                    )

                    self.assertEqual(
                        s.sessions(),
                        [
                            (
                                "sid-A",
                                "peer-A",
                                1,
                                "REVOKED"
                            )
                        ]
                    )

                    self.assertTrue(s.integrity())

    def test_retrust_cannot_revive_stale_evidence(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                with self.store(mode) as s:
                    self.assertTrue(
                        s.install("old", "peer-A", 1)
                    )

                    self.assertTrue(
                        s.revoke("peer-A")
                    )

                    self.assertTrue(
                        s.retrust("peer-A")
                    )

                    self.assertFalse(
                        s.install("stale", "peer-A", 1)
                    )

                    self.assertFalse(
                        s.install("stale2", "peer-A", 2)
                    )

                    self.assertFalse(s.admitted("old"))

                    self.assertTrue(
                        s.install("fresh", "peer-A", 3)
                    )

                    self.assertTrue(
                        s.admitted("fresh")
                    )

                    self.assertTrue(s.integrity())

    def test_independent_peer_isolation(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                with self.store(mode) as s:
                    self.assertTrue(
                        s.install("sid-A", "peer-A", 1)
                    )

                    self.assertTrue(
                        s.install("sid-B", "peer-B", 1)
                    )

                    self.assertTrue(
                        s.revoke("peer-A")
                    )

                    self.assertFalse(
                        s.admitted("sid-A")
                    )

                    self.assertTrue(
                        s.admitted("sid-B")
                    )

                    self.assertTrue(s.integrity())

    def test_concurrent_install_and_revoke(self):
        outcomes = {
            "install_first": 0,
            "revoke_first": 0
        }

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for mode in MODES:
                for iteration in range(ROUNDS):
                    with self.subTest(
                        mode=mode,
                        iteration=iteration
                    ):
                        with self.store(mode) as s:
                            barrier = threading.Barrier(2)

                            def install():
                                barrier.wait(TIMEOUT)
                                return s.install(
                                    "sid-A",
                                    "peer-A",
                                    1
                                )

                            def revoke():
                                barrier.wait(TIMEOUT)
                                return s.revoke("peer-A")

                            a = executor.submit(install)
                            b = executor.submit(revoke)

                            installed = a.result(TIMEOUT)

                            self.assertTrue(
                                b.result(TIMEOUT)
                            )

                            self.assertFalse(
                                s.admitted("sid-A")
                            )

                            if installed:
                                outcomes["install_first"] += 1

                                self.assertEqual(
                                    s.sessions(),
                                    [
                                        (
                                            "sid-A",
                                            "peer-A",
                                            1,
                                            "REVOKED"
                                        )
                                    ]
                                )
                            else:
                                outcomes["revoke_first"] += 1

                                self.assertEqual(
                                    s.sessions(), []
                                )

                            self.assertTrue(s.integrity())

        print("\nConcurrent outcomes:", outcomes)

    def test_controlled_writer_order(self):
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            for mode in MODES:
                for install_first in (False, True):
                    with self.subTest(
                        mode=mode,
                        install_first=install_first
                    ):
                        with self.store(mode) as s:
                            entered = threading.Event()
                            release = threading.Event()
                            second_started = threading.Event()

                            def second():
                                second_started.set()

                                if install_first:
                                    return s.revoke(
                                        "peer-A"
                                    )

                                return s.install(
                                    "sid-A",
                                    "peer-A",
                                    1
                                )

                            if install_first:
                                first = executor.submit(
                                    s.install,
                                    "sid-A",
                                    "peer-A",
                                    1,
                                    entered,
                                    release
                                )
                            else:
                                first = executor.submit(
                                    s.revoke,
                                    "peer-A",
                                    entered,
                                    release
                                )

                            try:
                                self.assertTrue(
                                    entered.wait(TIMEOUT)
                                )

                                other = executor.submit(
                                    second
                                )

                                self.assertTrue(
                                    second_started.wait(
                                        TIMEOUT
                                    )
                                )

                                self.assertFalse(
                                    other.done()
                                )

                            finally:
                                release.set()

                            self.assertTrue(
                                first.result(TIMEOUT)
                            )

                            self.assertEqual(
                                other.result(TIMEOUT),
                                install_first
                            )

                            self.assertFalse(
                                s.admitted("sid-A")
                            )

                            self.assertTrue(s.integrity())

    def test_concurrent_duplicate_installation(self):
        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            for mode in MODES:
                for iteration in range(ROUNDS):
                    with self.subTest(
                        mode=mode,
                        iteration=iteration
                    ):
                        with self.store(mode) as s:
                            barrier = threading.Barrier(8)

                            def install():
                                barrier.wait(TIMEOUT)

                                return s.install(
                                    "sid-A",
                                    "peer-A",
                                    1
                                )

                            futures = [
                                executor.submit(install)
                                for _ in range(8)
                            ]

                            results = [
                                f.result(TIMEOUT)
                                for f in futures
                            ]

                            self.assertEqual(
                                sum(results), 1
                            )

                            self.assertEqual(
                                len(s.sessions()), 1
                            )

                            self.assertTrue(
                                s.admitted("sid-A")
                            )

                            self.assertTrue(s.integrity())


if __name__ == "__main__":
    unittest.main(verbosity=2)
