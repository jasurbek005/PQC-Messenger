"""Persistent initiator ownership failure regression.

Synthetic provider handles.
Logical ownership only, not physical zeroization.
SQLite DELETE and WAL modes.
"""

import tempfile
import unittest

from pathlib import Path

from integrated_admission_v1 import AdmissionStore

from integrated_initiator_v1 import InitiatorCoordinator

from integrated_m1_v1 import (
    EphemeralCleanupError,
    EphemeralGenerationError,
)

from test_integrated_responder_v1 import SyntheticAdapter


class OwnershipAdapter(SyntheticAdapter):

    def __init__(self):

        super().__init__()

        self.generated = 0
        self.destroy_attempts = 0
        self.destroyed = 0
        self.live = []

        self.fail_sign = False
        self.fail_destroy = False
        self.fail_generate = False
        self.malformed_generate = False
        self.sign_hook = None

    def generate_ephemeral(self):

        handle = object()

        self.generated += 1
        self.live.append(handle)

        if self.fail_generate:
            raise RuntimeError(
                "Injected generation failure"
            )

        if self.malformed_generate:
            return (b"E" * 1216, handle, None)

        return b"E" * 1216, handle

    def sign(self, handle, message, context):

        if self.fail_sign:
            raise RuntimeError(
                "Injected signature failure"
            )

        if self.sign_hook is not None:
            self.sign_hook()

        return super().sign(
            handle, message, context
        )

    def destroy_ephemeral(self, handle):

        self.destroy_attempts += 1

        if self.fail_destroy:
            raise RuntimeError(
                "Injected destruction failure"
            )

        self.live.remove(handle)
        self.destroyed += 1


class InitiatorOwnershipRegression:

    def setUp(self):

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.store = AdmissionStore(
            Path(self.tmp.name) / "ownership.db",
            self.mode,
        )

        self.adapter = OwnershipAdapter()

        self.local = b"I" * 1984
        self.peer = b"R" * 1984

        self.now = 1000

        self.assertTrue(
            self.store.enroll(self.peer)
        )

        self.coordinator = InitiatorCoordinator(
            self.store,
            self.adapter,
            self.local,
            self.local,
            lambda: self.now,
        )

    def start(self):

        return self.coordinator.start(
            self.peer
        )

    def replay_states(self):

        with self.store.writer() as db:

            return db.execute(
                "SELECT state FROM replay"
            ).fetchall()

    def assert_clean_abort(self):

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 0
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assertEqual(
            self.replay_states(),
            [("ABORTED",)],
        )

        self.assertEqual(
            self.adapter.generated, 1
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(
            self.adapter.destroyed, 1
        )

        self.assertEqual(
            len(self.adapter.live), 0
        )

        self.assertTrue(
            self.store.integrity()
        )

    def assert_quarantined(self, attempts):

        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 1
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.replay_states(),
            [("RESERVED",)],
        )

        self.assertEqual(
            self.adapter.generated, 1
        )

        self.assertEqual(
            self.adapter.destroy_attempts,
            attempts,
        )

        self.assertEqual(
            self.adapter.destroyed, 0
        )

        self.assertEqual(
            len(self.adapter.live), 1
        )

        self.assertTrue(
            self.store.integrity()
        )

    def test_01_successful_cleanup(self):

        self.adapter.fail_sign = True

        with self.assertRaisesRegex(
            RuntimeError,
            "Injected signature failure",
        ):
            self.start()

        self.assert_clean_abort()

    def test_02_destruction_failure(self):

        self.adapter.fail_sign = True
        self.adapter.fail_destroy = True

        with self.assertRaises(
            EphemeralCleanupError
        ):
            self.start()

        self.assert_quarantined(attempts=1)

        handles = list(
            self.coordinator._quarantine.values()
        )

        self.assertIs(
            handles[0],
            self.adapter.live[0],
        )

    def test_03_uncertain_generation(self):

        self.adapter.fail_generate = True

        with self.assertRaises(
            EphemeralGenerationError
        ):
            self.start()

        self.assert_quarantined(attempts=0)

        self.assertEqual(
            list(
                self.coordinator._quarantine.values()
            ),
            [None],
        )

    def test_04_malformed_generation(self):

        self.adapter.malformed_generate = True

        with self.assertRaises(
            EphemeralGenerationError
        ):
            self.start()

        self.assert_quarantined(attempts=0)

    def test_05_clock_rollback(self):

        def rollback():
            self.now = 999

        self.adapter.sign_hook = rollback

        with self.assertRaises(ValueError):
            self.start()

        self.assert_clean_abort()

    def test_06_rollback_cleanup_failure(self):

        def rollback():
            self.now = 999

        self.adapter.sign_hook = rollback
        self.adapter.fail_destroy = True

        with self.assertRaisesRegex(
            RuntimeError,
            "Injected destruction failure",
        ):
            self.start()

        self.assert_quarantined(attempts=1)

        handles = list(
            self.coordinator._quarantine.values()
        )

        self.assertIs(
            handles[0],
            self.adapter.live[0],
        )

    def test_07_blocked_rejects_operations(self):

        self.adapter.fail_sign = True
        self.adapter.fail_destroy = True

        with self.assertRaises(
            EphemeralCleanupError
        ):
            self.start()

        self.assert_quarantined(attempts=1)

        self.adapter.fail_sign = False
        self.adapter.fail_destroy = False

        for _ in range(10):

            self.assertEqual(
                self.start(),
                ("COORDINATOR_BLOCKED", None),
            )

        self.assert_quarantined(attempts=1)


class TestInitiatorOwnershipDelete(
    InitiatorOwnershipRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestInitiatorOwnershipWal(
    InitiatorOwnershipRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
