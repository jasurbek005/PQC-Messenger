"""Completion cache process-crash regression.

Host SQLite research only.
No physical power-loss durability claim.
"""

import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from integrated_v1 import Role, CACHE_TTL_MS
from integrated_cache_v1 import CacheStore

from test_integrated_installation_crash_v1 import (
    make_fixture,
    make_binding,
    frame_arguments,
    install,
    NOW,
)


CHECKPOINTS = (
    "EXPIRY_MARKER",
    "CACHE_REMOVED",
    "AFTER_COMMIT",
)

TABLES = (
    "trust",
    "replay",
    "intent",
    "session",
    "wrapped_keys",
    "outgoing",
    "incoming",
    "completion",
    "completion_expiry",
)

EXPIRY = NOW + CACHE_TTL_MS


def snapshot(store):
    db = store.connect()

    try:
        return {
            table: db.execute(
                f"SELECT * FROM {table}"
            ).fetchall()
            for table in TABLES
        }
    finally:
        db.close()


def child(path, mode, target, fixture_path):
    if target not in CHECKPOINTS:
        raise ValueError("Invalid checkpoint")

    fixture = json.loads(
        Path(fixture_path).read_text()
    )

    binding = make_binding(fixture)

    if binding.context.role is not Role.RESPONDER:
        raise RuntimeError("Invalid role")

    store = CacheStore(path, mode)

    if store.reconcile(binding) != "COMPLETE":
        raise RuntimeError("Incomplete installation")

    reached = []

    def checkpoint(name):
        reached.append(name)

        if name == target:
            print(
                f"CRASH_REACHED:{name}",
                flush=True,
            )
            os.kill(os.getpid(), signal.SIGKILL)

    original_writer = store.writer

    # The original writer closes its connection.
    # Therefore AFTER_COMMIT is checked by successful
    # context-manager exit, not by querying closed DB.
    @contextmanager
    def committed_writer():
        with original_writer() as db:
            yield db

        if reached != [
            "EXPIRY_MARKER",
            "CACHE_REMOVED",
        ]:
            raise RuntimeError(
                "Unexpected checkpoint sequence"
            )

        checkpoint("AFTER_COMMIT")

    with patch.object(
        store, "writer", committed_writer
    ):
        result = store.expire_completion(
            binding,
            EXPIRY,
            checkpoint=checkpoint,
        )

    raise RuntimeError(
        f"Expected process termination: {result}"
    )


class CacheCrashRegression(unittest.TestCase):

    def check_crash(self, mode, target):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.db"
            fixture_path = Path(tmp) / "fixture.json"

            fixture = make_fixture(Role.RESPONDER)
            binding = make_binding(fixture)
            context = binding.context

            fixture_path.write_text(
                json.dumps(fixture)
            )

            store = CacheStore(path, mode)

            self.assertIs(
                store.enroll(context.peer_identity),
                True,
            )
            self.assertEqual(
                store.reserve(context, 1),
                "RESERVED",
            )
            self.assertEqual(
                store.prepare_intent(binding),
                "PREPARED",
            )
            self.assertEqual(
                store.acquire_fence(binding),
                1,
            )
            self.assertEqual(
                install(store, binding, fixture),
                "DURABLE",
            )

            self.assertEqual(
                store.reconcile(binding),
                "COMPLETE",
            )

            with store.writer() as db:
                self.assertEqual(
                    db.execute(
                        "UPDATE outgoing "
                        "SET next_counter=47 "
                        "WHERE sid=?",
                        (binding.sid,),
                    ).rowcount,
                    1,
                )

                self.assertEqual(
                    db.execute(
                        "UPDATE incoming "
                        "SET last_counter=31 "
                        "WHERE sid=?",
                        (binding.sid,),
                    ).rowcount,
                    1,
                )

            frames = frame_arguments(
                binding, fixture
            )

            before = snapshot(store)

            self.assertEqual(
                before["completion"],
                [(
                    binding.sid,
                    frames["m3"],
                    frames["m4"],
                    EXPIRY,
                )],
            )

            self.assertEqual(
                before["completion_expiry"], []
            )

            self.assertEqual(
                store.cache_status(
                    binding, EXPIRY - 1
                ),
                "AVAILABLE",
            )

            self.assertEqual(
                store.expire_completion(
                    binding, EXPIRY - 1
                ),
                "NOT_EXPIRED",
            )

            self.assertEqual(
                snapshot(store), before
            )

            expired = dict(before)

            expired["completion"] = []

            expired["completion_expiry"] = [(
                binding.sid,
                hashlib.sha256(
                    frames["m3"]
                ).digest(),
                hashlib.sha256(
                    frames["m4"]
                ).digest(),
                EXPIRY,
                EXPIRY,
            )]

            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--cache-crash-child",
                    str(path),
                    mode,
                    target,
                    str(fixture_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )

            self.assertEqual(
                process.returncode,
                -signal.SIGKILL,
                process.stderr,
            )

            self.assertEqual(
                process.stdout.splitlines(),
                [f"CRASH_REACHED:{target}"],
            )

            reopened = CacheStore(path, mode)

            self.assertTrue(reopened.integrity())

            db = reopened.connect()
            try:
                self.assertEqual(
                    db.execute(
                        "PRAGMA journal_mode"
                    ).fetchone()[0].upper(),
                    mode,
                )
            finally:
                db.close()

            self.assertEqual(
                reopened.reconcile(binding),
                "COMPLETE",
            )

            if target == "AFTER_COMMIT":
                self.assertEqual(
                    snapshot(reopened), expired
                )
                self.assertEqual(
                    reopened.cache_status(
                        binding, EXPIRY - 1
                    ),
                    "EXPIRED",
                )
                self.assertEqual(
                    reopened.expire_completion(
                        binding, EXPIRY + 1
                    ),
                    "ALREADY_EXPIRED",
                )
                outcome = "COMMITTED"

            else:
                self.assertEqual(
                    snapshot(reopened), before
                )
                self.assertEqual(
                    reopened.cache_status(
                        binding, EXPIRY - 1
                    ),
                    "AVAILABLE",
                )
                self.assertEqual(
                    reopened.cache_status(
                        binding, EXPIRY
                    ),
                    "EXPIRED",
                )
                self.assertEqual(
                    reopened.expire_completion(
                        binding, EXPIRY
                    ),
                    "EXPIRED",
                )
                outcome = "ROLLED_BACK"

            self.assertEqual(
                snapshot(reopened), expired
            )

            for _ in range(3):
                final = CacheStore(path, mode)

                self.assertEqual(
                    final.reconcile(binding),
                    "COMPLETE",
                )
                self.assertEqual(
                    final.reconcile(
                        binding,
                        reported_durable=True,
                    ),
                    "COMPLETE",
                )
                self.assertEqual(
                    final.cache_status(
                        binding, EXPIRY + 1
                    ),
                    "EXPIRED",
                )
                self.assertEqual(
                    final.expire_completion(
                        binding, EXPIRY + 1
                    ),
                    "ALREADY_EXPIRED",
                )
                self.assertEqual(
                    final.replay_state(context),
                    "CONSUMED",
                )
                self.assertEqual(
                    final.pending_count(), 0
                )
                self.assertEqual(
                    final.cache_count(), 0
                )
                self.assertEqual(
                    snapshot(final), expired
                )
                self.assertTrue(final.integrity())

            print(
                f"CACHE CRASH PASS: "
                f"{mode} {target} => {outcome}",
                flush=True,
            )

    def test_01_delete_expiry_marker(self):
        self.check_crash(
            "DELETE", "EXPIRY_MARKER"
        )

    def test_02_delete_cache_removed(self):
        self.check_crash(
            "DELETE", "CACHE_REMOVED"
        )

    def test_03_delete_after_commit(self):
        self.check_crash(
            "DELETE", "AFTER_COMMIT"
        )

    def test_04_wal_expiry_marker(self):
        self.check_crash(
            "WAL", "EXPIRY_MARKER"
        )

    def test_05_wal_cache_removed(self):
        self.check_crash(
            "WAL", "CACHE_REMOVED"
        )

    def test_06_wal_after_commit(self):
        self.check_crash(
            "WAL", "AFTER_COMMIT"
        )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--cache-crash-child"]:
        child(*sys.argv[2:])
    else:
        unittest.main(verbosity=2)
