import hashlib
import sqlite3
import tempfile
import threading
import unittest

from collections import deque
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


GLOBAL_LIMIT = 64
PEER_LIMIT = 2
WORKER_LIMIT = 4
QUEUE_LIMIT = 16

THREADS = 8
ROUNDS = 20
TIMEOUT = 10
MODES = ("DELETE", "WAL")


def replay_key(role, local, peer, hid):
    if role not in (1, 2):
        raise ValueError("role")

    if len(local) != 1984 or len(peer) != 1984:
        raise ValueError("identity length")

    if len(hid) != 32:
        raise ValueError("handshake ID length")

    return hashlib.sha256(
        b"PQC-Messenger-HS-v1-Replay"
        + bytes([role])
        + local
        + peer
        + hid
    ).digest()


def identity(number):
    return hashlib.shake_256(
        f"public-test-identity-{number}".encode()
    ).digest(1984)


LOCAL = identity(0)


@contextmanager
def connect(path):
    db = sqlite3.connect(
        path,
        timeout=TIMEOUT,
        isolation_level=None
    )

    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        yield db
    finally:
        db.close()


class Store:

    def __init__(self, path, mode):
        self.path = path

        with connect(path) as db:
            actual = db.execute(
                f"PRAGMA journal_mode={mode}"
            ).fetchone()[0]

            assert actual.upper() == mode

            db.executescript("""
                CREATE TABLE IF NOT EXISTS replay (
                    replay_key BLOB PRIMARY KEY,
                    peer BLOB NOT NULL,
                    state TEXT NOT NULL
                        CHECK(state IN (
                            'RESERVED',
                            'RECOVERY',
                            'CONSUMED',
                            'ABORTED'
                        ))
                );

                CREATE INDEX IF NOT EXISTS replay_peer
                ON replay(peer, state);
            """)

    def reserve(self, peer, hid, role=2):
        key = replay_key(role, LOCAL, peer, hid)

        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")

            try:
                existing = db.execute(
                    """
                    SELECT state FROM replay
                    WHERE replay_key=?
                    """,
                    (key,)
                ).fetchone()

                if existing is not None:
                    db.execute("ROLLBACK")
                    return "REPLAY"

                total = db.execute(
                    """
                    SELECT COUNT(*) FROM replay
                    WHERE state IN (
                        'RESERVED', 'RECOVERY'
                    )
                    """
                ).fetchone()[0]

                if total >= GLOBAL_LIMIT:
                    db.execute("ROLLBACK")
                    return "GLOBAL_LIMIT"

                count = db.execute(
                    """
                    SELECT COUNT(*) FROM replay
                    WHERE peer=?
                      AND state IN (
                        'RESERVED', 'RECOVERY'
                      )
                    """,
                    (peer,)
                ).fetchone()[0]

                if count >= PEER_LIMIT:
                    db.execute("ROLLBACK")
                    return "PEER_LIMIT"

                db.execute(
                    """
                    INSERT INTO replay
                    VALUES (?, ?, 'RESERVED')
                    """,
                    (key, peer)
                )

                db.execute("COMMIT")
                return "ACCEPTED"

            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def transition(self, peer, hid, old, new):
        allowed = {
            ("RESERVED", "RECOVERY"),
            ("RESERVED", "ABORTED"),
            ("RESERVED", "CONSUMED")
        }

        if (old, new) not in allowed:
            return False

        key = replay_key(2, LOCAL, peer, hid)

        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")

            try:
                cursor = db.execute(
                    """
                    UPDATE replay
                    SET state=?
                    WHERE replay_key=?
                      AND state=?
                    """,
                    (new, key, old)
                )

                db.execute("COMMIT")
                return cursor.rowcount == 1

            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def pending(self):
        with connect(self.path) as db:
            return db.execute(
                """
                SELECT COUNT(*) FROM replay
                WHERE state IN (
                    'RESERVED', 'RECOVERY'
                )
                """
            ).fetchone()[0]

    def integrity(self):
        with connect(self.path) as db:
            return (
                db.execute(
                    "PRAGMA integrity_check"
                ).fetchall() == [("ok",)]
            )


class Scheduler:

    def __init__(self):
        self.lock = threading.Lock()
        self.running = set()
        self.waiting = deque()

    def admit(self, job):
        with self.lock:
            if (
                job in self.running
                or job in self.waiting
            ):
                return "DUPLICATE"

            if len(self.running) < WORKER_LIMIT:
                self.running.add(job)
                return "RUNNING"

            if len(self.waiting) >= QUEUE_LIMIT:
                return "FULL"

            self.waiting.append(job)
            return "QUEUED"

    def complete(self, job):
        with self.lock:
            if job not in self.running:
                return False

            self.running.remove(job)

            if self.waiting:
                next_job = self.waiting.popleft()
                self.running.add(next_job)

            return True

    def snapshot(self):
        with self.lock:
            return (
                set(self.running),
                tuple(self.waiting)
            )


def race(executor, actions):
    barrier = threading.Barrier(len(actions))

    def run(action):
        barrier.wait(TIMEOUT)
        return action()

    futures = [
        executor.submit(run, action)
        for action in actions
    ]

    return [
        f.result(TIMEOUT)
        for f in futures
    ]


def hid(number):
    return number.to_bytes(32, "big")


class ConcurrentResourceTests(unittest.TestCase):

    @contextmanager
    def store(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "resources.db")
            yield Store(path, mode)

    def test_concurrent_duplicate_reservation(self):
        peer = identity(1)

        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for mode in MODES:
                for _ in range(ROUNDS):
                    with self.store(mode) as s:
                        results = race(
                            executor,
                            [
                                lambda: s.reserve(
                                    peer, hid(1)
                                )
                            ] * THREADS
                        )

                        self.assertEqual(
                            results.count("ACCEPTED"), 1
                        )

                        self.assertEqual(
                            results.count("REPLAY"), 7
                        )

                        self.assertEqual(s.pending(), 1)
                        self.assertTrue(s.integrity())

    def test_concurrent_peer_limit(self):
        peer = identity(1)

        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for mode in MODES:
                for _ in range(ROUNDS):
                    with self.store(mode) as s:
                        results = race(
                            executor,
                            [
                                lambda i=i: s.reserve(
                                    peer, hid(i)
                                )
                                for i in range(THREADS)
                            ]
                        )

                        self.assertEqual(
                            results.count("ACCEPTED"),
                            PEER_LIMIT
                        )

                        self.assertEqual(
                            results.count("PEER_LIMIT"),
                            THREADS - PEER_LIMIT
                        )

                        self.assertEqual(
                            s.pending(), PEER_LIMIT
                        )

                        self.assertTrue(s.integrity())

    def test_concurrent_global_limit(self):
        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for mode in MODES:
                for _ in range(ROUNDS):
                    with self.store(mode) as s:
                        for i in range(63):
                            self.assertEqual(
                                s.reserve(
                                    identity(i + 1),
                                    hid(i)
                                ),
                                "ACCEPTED"
                            )

                        results = race(
                            executor,
                            [
                                lambda i=i: s.reserve(
                                    identity(100 + i),
                                    hid(i)
                                )
                                for i in range(THREADS)
                            ]
                        )

                        self.assertEqual(
                            results.count("ACCEPTED"), 1
                        )

                        self.assertEqual(
                            results.count("GLOBAL_LIMIT"), 7
                        )

                        self.assertEqual(
                            s.pending(), GLOBAL_LIMIT
                        )

                        self.assertTrue(s.integrity())

    def test_recovery_retains_capacity(self):
        peer = identity(1)

        for mode in MODES:
            with self.store(mode) as s:
                self.assertEqual(
                    s.reserve(peer, hid(1)),
                    "ACCEPTED"
                )

                self.assertTrue(
                    s.transition(
                        peer, hid(1),
                        "RESERVED", "RECOVERY"
                    )
                )

                self.assertEqual(
                    s.reserve(peer, hid(2)),
                    "ACCEPTED"
                )

                self.assertEqual(
                    s.reserve(peer, hid(3)),
                    "PEER_LIMIT"
                )

                self.assertFalse(
                    s.transition(
                        peer, hid(1),
                        "RECOVERY", "ABORTED"
                    )
                )

                self.assertEqual(s.pending(), 2)
                self.assertTrue(s.integrity())

    def test_terminal_replay_persistence(self):
        peer = identity(1)

        for mode in MODES:
            for terminal in ("ABORTED", "CONSUMED"):
                with self.store(mode) as s:
                    self.assertEqual(
                        s.reserve(peer, hid(1)),
                        "ACCEPTED"
                    )

                    self.assertTrue(
                        s.transition(
                            peer, hid(1),
                            "RESERVED", terminal
                        )
                    )

                    reopened = Store(s.path, mode)

                    self.assertEqual(
                        reopened.reserve(peer, hid(1)),
                        "REPLAY"
                    )

                    self.assertEqual(
                        reopened.pending(), 0
                    )

                    self.assertEqual(
                        reopened.reserve(peer, hid(2)),
                        "ACCEPTED"
                    )

                    self.assertTrue(
                        reopened.integrity()
                    )

    def test_canonical_peer_isolation(self):
        for mode in MODES:
            with self.store(mode) as s:
                a = identity(1)
                b = identity(2)

                self.assertEqual(
                    s.reserve(a, hid(1)),
                    "ACCEPTED"
                )

                self.assertEqual(
                    s.reserve(b, hid(1)),
                    "ACCEPTED"
                )

                self.assertEqual(
                    s.reserve(a, hid(1)),
                    "REPLAY"
                )

                self.assertEqual(
                    s.reserve(b, hid(1)),
                    "REPLAY"
                )

                self.assertEqual(s.pending(), 2)
                self.assertTrue(s.integrity())

    def test_concurrent_worker_saturation(self):
        with ThreadPoolExecutor(
            max_workers=32
        ) as executor:

            for _ in range(100):
                scheduler = Scheduler()

                results = race(
                    executor,
                    [
                        lambda i=i: scheduler.admit(i)
                        for i in range(32)
                    ]
                )

                self.assertEqual(
                    results.count("RUNNING"), 4
                )

                self.assertEqual(
                    results.count("QUEUED"), 16
                )

                self.assertEqual(
                    results.count("FULL"), 12
                )

                running, waiting = scheduler.snapshot()

                self.assertEqual(len(running), 4)
                self.assertEqual(len(waiting), 16)

                self.assertFalse(
                    running.intersection(waiting)
                )

    def test_duplicate_job_admission(self):
        with ThreadPoolExecutor(
            max_workers=THREADS
        ) as executor:

            for _ in range(100):
                scheduler = Scheduler()

                results = race(
                    executor,
                    [lambda: scheduler.admit(1)]
                    * THREADS
                )

                self.assertEqual(
                    results.count("RUNNING"), 1
                )

                self.assertEqual(
                    results.count("DUPLICATE"), 7
                )

    def test_fifo_and_duplicate_completion(self):
        for _ in range(100):
            scheduler = Scheduler()

            for i in range(20):
                scheduler.admit(i)

            for i in range(20):
                running, waiting = scheduler.snapshot()

                self.assertIn(i, running)

                expected = (
                    waiting[0] if waiting else None
                )

                self.assertTrue(
                    scheduler.complete(i)
                )

                self.assertFalse(
                    scheduler.complete(i)
                )

                running, waiting = scheduler.snapshot()

                self.assertLessEqual(
                    len(running), WORKER_LIMIT
                )

                if expected is not None:
                    self.assertIn(expected, running)

            self.assertEqual(
                scheduler.snapshot(),
                (set(), ())
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
