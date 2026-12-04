"""Reservation transaction process-crash regression.

Host SQLite research only.
No physical power-loss durability claim.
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
from integrated_coordinator_store_v1 import CoordinatorStore

from test_integrated_orphan_crash_v1 import (
    make_context,
    snapshot,
)


def child(path, mode, role_name):

    context = make_context(Role[role_name])
    store = CoordinatorStore(path, mode)

    original_writer = store.writer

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
                "RESERVED",
            )

            if row != expected:
                raise RuntimeError(
                    "Reservation INSERT not observed"
                )

            print(
                "CRASH_REACHED:RESERVATION_PRECOMMIT",
                flush=True,
            )

            os.kill(os.getpid(), signal.SIGKILL)

            raise RuntimeError(
                "SIGKILL did not terminate child"
            )

    with patch.object(store, "writer", crash_writer):

        result = store.reserve(context, 1)

    raise RuntimeError(
        f"Unexpected reservation return: {result}"
    )


class ReservationAtomicityRegression(unittest.TestCase):

    def check_crash(self, mode, role):

        with tempfile.TemporaryDirectory() as tmp:

            path = str(Path(tmp) / "reservation.db")
            context = make_context(role)

            store = CoordinatorStore(path, mode)

            self.assertIs(
                store.enroll(context.peer_identity),
                True,
            )

            self.assertEqual(store.pending_count(), 0)
            self.assertIsNone(store.replay_state(context))
            self.assertTrue(store.integrity())

            before = snapshot(store)

            self.assertEqual(
                before["trust"],
                [(context.peer_identity, 1, 1, 0)],
            )

            for table, rows in before.items():
                if table != "trust":
                    self.assertEqual(rows, [], msg=table)

            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--reservation-crash-child",
                    path,
                    mode,
                    role.name,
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
                ["CRASH_REACHED:RESERVATION_PRECOMMIT"],
            )

            for _ in range(3):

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

                self.assertEqual(
                    snapshot(reopened),
                    before,
                )

                self.assertIsNone(
                    reopened.replay_state(context)
                )

                self.assertEqual(
                    reopened.pending_count(),
                    0,
                )

                self.assertEqual(
                    reopened.abort_reservation(context, 1),
                    "NOT_FOUND",
                )

                self.assertEqual(
                    snapshot(reopened),
                    before,
                )

            # A reservation that never committed
            # must not create a durable replay marker.
            self.assertEqual(
                reopened.reserve(context, 1),
                "RESERVED",
            )

            self.assertEqual(
                reopened.pending_count(),
                1,
            )

            self.assertEqual(
                reopened.reserve(context, 1),
                "DUPLICATE",
            )

            self.assertEqual(
                reopened.abort_reservation(context, 1),
                "ABORTED",
            )

            final = CoordinatorStore(path, mode)

            expected = dict(before)

            expected["replay"] = [(
                context.replay_key,
                int(role),
                context.local_identity,
                context.peer_identity,
                context.handshake_id,
                1,
                "ABORTED",
            )]

            self.assertEqual(snapshot(final), expected)
            self.assertEqual(final.pending_count(), 0)

            self.assertEqual(
                final.reserve(context, 1),
                "DUPLICATE",
            )

            self.assertEqual(
                final.abort_reservation(context, 1),
                "ALREADY_ABORTED",
            )

            self.assertEqual(snapshot(final), expected)
            self.assertTrue(final.integrity())

            print(
                f"RESERVATION ATOMICITY PASS: "
                f"{mode} {role.name} "
                f"PRECOMMIT => ROLLED_BACK "
                f"retry=RESERVED",
                flush=True,
            )

    def test_01_delete_initiator(self):
        self.check_crash("DELETE", Role.INITIATOR)

    def test_02_delete_responder(self):
        self.check_crash("DELETE", Role.RESPONDER)

    def test_03_wal_initiator(self):
        self.check_crash("WAL", Role.INITIATOR)

    def test_04_wal_responder(self):
        self.check_crash("WAL", Role.RESPONDER)


if __name__ == "__main__":

    if sys.argv[1:2] == ["--reservation-crash-child"]:
        child(*sys.argv[2:])
    else:
        unittest.main(verbosity=2)
