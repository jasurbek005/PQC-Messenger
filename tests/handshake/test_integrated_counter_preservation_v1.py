"""Integrated durable counter preservation regression.

Host SQLite research only.
Synthetic counter values, not message encryption.
"""

import tempfile
import unittest

from pathlib import Path

import test_integrated_installation_crash_v1 as fixture

from integrated_v1 import Role
from integrated_recovery_v1 import RecoveryStore


class CounterPreservationRegression(unittest.TestCase):

    def snapshot(self, store):
        db = store.connect()
        try:
            return {
                table: db.execute(
                    f"SELECT * FROM {table}"
                ).fetchall()
                for table in (
                    "trust",
                    "replay",
                    "intent",
                    "session",
                    "wrapped_keys",
                    "outgoing",
                    "incoming",
                    "completion",
                )
            }
        finally:
            db.close()

    def check_preservation(self, mode, role):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "counter.db"

            data = fixture.make_fixture(role)
            binding = fixture.make_binding(data)
            context = binding.context

            store = RecoveryStore(path, mode)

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
                fixture.install(store, binding, data),
                "DURABLE",
            )

            self.assertEqual(
                store.reconcile(binding),
                "COMPLETE",
            )

            initial = self.snapshot(store)

            self.assertEqual(
                initial["outgoing"],
                [(binding.sid, 0)],
            )

            self.assertEqual(
                initial["incoming"],
                [(binding.sid, None)],
            )

            # Simulate previously committed counter use.
            with store.writer() as db:
                changed = db.execute(
                    """UPDATE outgoing
                       SET next_counter=47
                       WHERE sid=?""",
                    (binding.sid,),
                ).rowcount

                self.assertEqual(changed, 1)

                changed = db.execute(
                    """UPDATE incoming
                       SET last_counter=31
                       WHERE sid=?""",
                    (binding.sid,),
                ).rowcount

                self.assertEqual(changed, 1)

            expected = dict(initial)

            expected["outgoing"] = [
                (binding.sid, 47)
            ]

            expected["incoming"] = [
                (binding.sid, 31)
            ]

            self.assertEqual(
                self.snapshot(store),
                expected,
            )

            for attempt in range(3):
                reopened = RecoveryStore(path, mode)

                self.assertEqual(
                    self.snapshot(reopened),
                    expected,
                )

                self.assertEqual(
                    reopened.reconcile(binding),
                    "COMPLETE",
                )

                self.assertEqual(
                    reopened.reconcile(
                        binding,
                        reported_durable=True,
                    ),
                    "COMPLETE",
                )

                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "ALREADY_COMMITTED",
                )

                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "BLOCKED",
                )

                self.assertIsNone(
                    reopened.acquire_fence(binding)
                )

                self.assertEqual(
                    reopened.reserve(context, 1),
                    "DUPLICATE",
                )

                self.assertEqual(
                    fixture.install(
                        reopened,
                        binding,
                        data,
                    ),
                    "INVALID_INTENT_STATE",
                )

                self.assertEqual(
                    reopened.replay_state(context),
                    "CONSUMED",
                )

                self.assertEqual(
                    reopened.pending_count(),
                    0,
                )

                self.assertEqual(
                    self.snapshot(reopened),
                    expected,
                )

                self.assertTrue(
                    reopened.integrity()
                )

            final = RecoveryStore(path, mode)

            self.assertEqual(
                self.snapshot(final),
                expected,
            )

            self.assertTrue(final.integrity())

            print(
                f"COUNTER PASS: {mode} {role.name} "
                "outgoing=47 incoming=31",
                flush=True,
            )

    def test_01_delete_initiator(self):
        self.check_preservation(
            "DELETE", Role.INITIATOR
        )

    def test_02_delete_responder(self):
        self.check_preservation(
            "DELETE", Role.RESPONDER
        )

    def test_03_wal_initiator(self):
        self.check_preservation(
            "WAL", Role.INITIATOR
        )

    def test_04_wal_responder(self):
        self.check_preservation(
            "WAL", Role.RESPONDER
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
