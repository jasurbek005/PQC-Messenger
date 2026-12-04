"""Pre-intent reservation process-crash regression.

Host SQLite research only.

Explicit abort is authorized by the test harness after
confirmed termination of its sole reservation owner.

No automatic orphan detection or production ownership
guarantee is provided by these tests.
"""

import os
import signal
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path

from integrated_v1 import ContextIdentity, Role
from integrated_activation_v1 import InstallationBinding
from integrated_coordinator_store_v1 import CoordinatorStore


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


def make_context(role):
    return ContextIdentity(
        role,
        b"A" * 1984,
        b"B" * 1984,
        b"H" * 32,
    )


def snapshot(store):
    db = store.connect()

    try:
        db.execute("BEGIN")

        result = {
            table: db.execute(
                f"SELECT * FROM {table}"
            ).fetchall()
            for table in TABLES
        }

        db.execute("COMMIT")

        return result

    finally:
        db.close()


def child(path, mode, role_name):
    context = make_context(Role[role_name])
    store = CoordinatorStore(path, mode)

    result = store.reserve(context, 1)

    if result != "RESERVED":
        raise RuntimeError(
            f"Reservation failed: {result}"
        )

    print(
        "CRASH_REACHED:RESERVATION_COMMITTED",
        flush=True,
    )

    os.kill(os.getpid(), signal.SIGKILL)

    raise RuntimeError("SIGKILL did not terminate child")


class OrphanCrashRegression(unittest.TestCase):

    def check_crash(self, mode, role):

        with tempfile.TemporaryDirectory() as tmp:

            path = str(Path(tmp) / "orphan.db")

            context = make_context(role)

            # Synthetic probe only; no real intent exists.
            binding = InstallationBinding(
                context,
                b"I" * 32,
                b"T" * 64,
                1,
                1,
            )

            store = CoordinatorStore(path, mode)

            self.assertIs(
                store.enroll(context.peer_identity),
                True,
            )

            self.assertEqual(store.pending_count(), 0)
            self.assertTrue(store.integrity())

            before = snapshot(store)

            self.assertEqual(
                before["trust"],
                [(context.peer_identity, 1, 1, 0)],
            )

            for table in TABLES:
                if table != "trust":
                    self.assertEqual(
                        before[table], [], msg=table
                    )

            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--orphan-crash-child",
                    path,
                    mode,
                    role.name,
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )

            # External ownership evidence:
            # the sole child process has terminated.
            self.assertEqual(
                process.returncode,
                -signal.SIGKILL,
                msg=process.stdout + process.stderr,
            )

            self.assertEqual(
                process.stdout.splitlines(),
                ["CRASH_REACHED:RESERVATION_COMMITTED"],
            )

            reopened = CoordinatorStore(path, mode)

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

            replay = (
                context.replay_key,
                int(role),
                context.local_identity,
                context.peer_identity,
                context.handshake_id,
                1,
                "RESERVED",
            )

            reserved = dict(before)
            reserved["replay"] = [replay]

            self.assertEqual(
                snapshot(reopened),
                reserved,
            )

            self.assertEqual(
                reopened.replay_state(context),
                "RESERVED",
            )

            self.assertEqual(
                reopened.pending_count(),
                1,
            )

            self.assertIsNone(
                reopened.read_intent(binding)
            )

            self.assertEqual(
                reopened.reserve(context, 1),
                "DUPLICATE",
            )

            self.assertEqual(
                reopened.reconcile(binding),
                "CONFLICT",
            )

            self.assertEqual(
                reopened.fence_recovery(binding),
                "CONFLICT",
            )

            self.assertEqual(
                reopened.finalize_abort(binding),
                "BLOCKED",
            )

            self.assertIsNone(
                reopened.acquire_fence(binding)
            )

            self.assertEqual(
                reopened.abort_reservation(context, 2),
                "CONFLICT",
            )

            self.assertEqual(
                snapshot(reopened),
                reserved,
            )

            # No other worker can own this isolated fixture.
            # The harness has already confirmed child death.
            self.assertEqual(
                reopened.abort_reservation(context, 1),
                "ABORTED",
            )

            aborted = dict(before)

            aborted["replay"] = [
                replay[:-1] + ("ABORTED",)
            ]

            self.assertEqual(
                snapshot(reopened),
                aborted,
            )

            for _ in range(3):

                final = CoordinatorStore(path, mode)

                self.assertTrue(final.integrity())

                self.assertEqual(
                    final.pending_count(),
                    0,
                )

                self.assertEqual(
                    final.replay_state(context),
                    "ABORTED",
                )

                self.assertEqual(
                    final.reserve(context, 1),
                    "DUPLICATE",
                )

                self.assertEqual(
                    final.abort_reservation(context, 1),
                    "ALREADY_ABORTED",
                )

                self.assertEqual(
                    final.prepare_intent(binding),
                    "INVALID_RESERVATION",
                )

                self.assertIsNone(
                    final.read_intent(binding)
                )

                self.assertIsNone(
                    final.acquire_fence(binding)
                )

                self.assertEqual(
                    snapshot(final),
                    aborted,
                )

            print(
                f"ORPHAN CRASH PASS: "
                f"{mode} {role.name} "
                f"RESERVED => ABORTED "
                f"pending=0 replay=DUPLICATE",
                flush=True,
            )

    def test_01_delete_initiator(self):
        self.check_crash(
            "DELETE", Role.INITIATOR
        )

    def test_02_delete_responder(self):
        self.check_crash(
            "DELETE", Role.RESPONDER
        )

    def test_03_wal_initiator(self):
        self.check_crash(
            "WAL", Role.INITIATOR
        )

    def test_04_wal_responder(self):
        self.check_crash(
            "WAL", Role.RESPONDER
        )


if __name__ == "__main__":

    if sys.argv[1:2] == ["--orphan-crash-child"]:
        child(*sys.argv[2:])
    else:
        unittest.main(verbosity=2)
