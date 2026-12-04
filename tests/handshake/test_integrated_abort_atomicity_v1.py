"""Pre-intent abort transaction crash regression.

Host SQLite research only.
The isolated harness controls reservation ownership.
No automatic orphan detection or power-loss claim.
"""

import os
import signal
import subprocess
import sys
import tempfile
import unittest

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from integrated_v1 import Role
from integrated_activation_v1 import InstallationBinding
from integrated_coordinator_store_v1 import CoordinatorStore

from test_integrated_orphan_crash_v1 import (
    make_context,
    snapshot,
)


CHECKPOINTS = (
    "PRECOMMIT",
    "AFTER_COMMIT",
)


def child(path, mode, role_name, target):

    if target not in CHECKPOINTS:
        raise ValueError("Invalid checkpoint")

    context = make_context(Role[role_name])
    store = CoordinatorStore(path, mode)

    if store.replay_state(context) != "RESERVED":
        raise RuntimeError("Missing reservation")

    original_writer = store.writer

    def crash():

        print(
            f"CRASH_REACHED:ABORT_{target}",
            flush=True,
        )

        os.kill(os.getpid(), signal.SIGKILL)

        raise RuntimeError("SIGKILL failed")

    @contextmanager
    def crash_writer():

        with original_writer() as db:

            yield db

            if not db.in_transaction:
                raise RuntimeError(
                    "Expected active transaction"
                )

            row = db.execute(
                """SELECT role,local_identity,peer,
                          handshake_id,revision,state
                   FROM replay
                   WHERE replay_key=?""",
                (context.replay_key,),
            ).fetchone()

            expected = (
                int(context.role),
                context.local_identity,
                context.peer_identity,
                context.handshake_id,
                1,
                "ABORTED",
            )

            if row != expected:
                raise RuntimeError(
                    "Abort UPDATE not observed"
                )

            if target == "PRECOMMIT":
                crash()

        # The original writer has committed
        # and closed its connection.
        if target == "AFTER_COMMIT":
            crash()

    with patch.object(store, "writer", crash_writer):

        result = store.abort_reservation(context, 1)

    raise RuntimeError(
        f"Unexpected abort return: {result}"
    )


class AbortAtomicityRegression(unittest.TestCase):

    def check_crash(self, mode, role, target):

        with tempfile.TemporaryDirectory() as tmp:

            path = str(Path(tmp) / "abort.db")
            context = make_context(role)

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

            self.assertEqual(
                store.reserve(context, 1),
                "RESERVED",
            )

            self.assertEqual(
                store.pending_count(), 1
            )

            self.assertTrue(store.integrity())

            reserved = snapshot(store)

            replay = (
                context.replay_key,
                int(role),
                context.local_identity,
                context.peer_identity,
                context.handshake_id,
                1,
                "RESERVED",
            )

            self.assertEqual(
                reserved["replay"], [replay]
            )

            self.assertEqual(
                reserved["trust"],
                [(context.peer_identity, 1, 1, 0)],
            )

            for table, rows in reserved.items():
                if table not in ("trust", "replay"):
                    self.assertEqual(
                        rows, [], msg=table
                    )

            aborted = dict(reserved)

            aborted["replay"] = [
                replay[:-1] + ("ABORTED",)
            ]

            # The parent performs no concurrent work.
            # The child has exclusive fixture authority.
            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--abort-crash-child",
                    path,
                    mode,
                    role.name,
                    target,
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )

            self.assertEqual(
                process.returncode,
                -signal.SIGKILL,
                msg=process.stdout + process.stderr,
            )

            self.assertEqual(
                process.stdout.splitlines(),
                [f"CRASH_REACHED:ABORT_{target}"],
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

            self.assertIsNone(
                reopened.read_intent(binding)
            )

            self.assertEqual(
                reopened.reserve(context, 1),
                "DUPLICATE",
            )

            if target == "PRECOMMIT":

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

                self.assertEqual(
                    reopened.abort_reservation(
                        context, 2
                    ),
                    "CONFLICT",
                )

                self.assertEqual(
                    snapshot(reopened),
                    reserved,
                )

                # Child death has been confirmed.
                self.assertEqual(
                    reopened.abort_reservation(
                        context, 1
                    ),
                    "ABORTED",
                )

                outcome = "ROLLED_BACK"

            else:

                self.assertEqual(
                    snapshot(reopened),
                    aborted,
                )

                self.assertEqual(
                    reopened.replay_state(context),
                    "ABORTED",
                )

                self.assertEqual(
                    reopened.pending_count(),
                    0,
                )

                self.assertEqual(
                    reopened.abort_reservation(
                        context, 1
                    ),
                    "ALREADY_ABORTED",
                )

                outcome = "COMMITTED"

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
                    final.abort_reservation(
                        context, 1
                    ),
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
                f"ABORT ATOMICITY PASS: "
                f"{mode} {role.name} {target} "
                f"=> {outcome}",
                flush=True,
            )


def make_test(mode, role, target):

    def test(self):
        self.check_crash(mode, role, target)

    return test


for mode in ("DELETE", "WAL"):
    for role in (Role.INITIATOR, Role.RESPONDER):
        for target in CHECKPOINTS:

            name = (
                f"test_{mode.lower()}_"
                f"{role.name.lower()}_"
                f"{target.lower()}"
            )

            setattr(
                AbortAtomicityRegression,
                name,
                make_test(mode, role, target),
            )


if __name__ == "__main__":

    if sys.argv[1:2] == ["--abort-crash-child"]:
        child(*sys.argv[2:])
    else:
        unittest.main(verbosity=2)
