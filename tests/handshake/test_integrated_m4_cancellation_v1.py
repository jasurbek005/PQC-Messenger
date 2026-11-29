"""M4 cancellation regression with synthetic cryptography."""

import unittest

from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import OperationState

from test_integrated_receive_m3_v1 import (
    ReceiveM3Regression,
)


class M4CancellationRegression:

    setUp = ReceiveM3Regression.setUp
    stage = ReceiveM3Regression.stage
    assert_ready = ReceiveM3Regression.assert_ready
    assert_aborted = ReceiveM3Regression.assert_aborted

    def ready(self, hid=b"H" * 32):
        handle, original, third = self.stage(hid)

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        self.assert_ready(handle, original, third)

        return handle, original, third

    def assert_blocked(self, handle):
        self.assertTrue(self.coordinator.blocked())

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            self.coordinator.receive_m3(handle, b""),
            "COORDINATOR_BLOCKED",
        )

        self.assertTrue(self.store.integrity())

    def test_01_cancel_ready(self):
        handle, _, third = self.ready()

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "NOT_FOUND",
        )

    def test_02_duplicate_cancel(self):
        handle, _, _ = self.ready()

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=AssertionError(
                "Repeated durable abort"
            ),
        ):
            self.assertEqual(
                self.coordinator.cancel_staged(handle),
                "NOT_FOUND",
            )

        self.assert_aborted(handle)

    def test_03_forged_handle(self):
        handle, original, third = self.ready()

        self.assertEqual(
            self.coordinator.cancel_staged(
                replace(handle)
            ),
            "NOT_FOUND",
        )

        self.assert_ready(handle, original, third)

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_04_expired_context(self):
        handle, _, _ = self.ready()

        self.now = 61000

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_05_revoked_context(self):
        handle, _, _ = self.ready()

        self.store.revoke(self.initiator)

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_06_missing_candidate(self):
        handle, _, _ = self.ready()

        key = handle.context.replay_key

        del self.coordinator._m4_candidates[key]

        with self.assertRaises(RuntimeError):
            self.coordinator.cancel_staged(handle)

        self.assert_blocked(handle)

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

    def test_07_conflicting_ownership(self):
        handle, original, _ = self.ready()

        key = handle.context.replay_key

        self.coordinator._candidates[key] = original

        with self.assertRaises(RuntimeError):
            self.coordinator.cancel_staged(handle)

        self.assert_blocked(handle)

        self.assertIn(
            key, self.coordinator._candidates
        )

        self.assertIn(
            key, self.coordinator._m4_candidates
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

    def test_08_wrong_ticket_operation(self):
        handle, _, _ = self.ready()

        key = handle.context.replay_key

        ticket, candidate = (
            self.coordinator._m4_candidates[key]
        )

        forged = replace(
            ticket,
            operation=ticket.operation + 1,
        )

        self.coordinator._m4_candidates[key] = (
            forged,
            candidate,
        )

        with self.assertRaises(RuntimeError):
            self.coordinator.cancel_staged(handle)

        self.assert_blocked(handle)

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

    def test_09_abort_rejected(self):
        handle, _, _ = self.ready()

        with patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED",
        ):
            with self.assertRaises(RuntimeError):
                self.coordinator.cancel_staged(handle)

        self.assert_blocked(handle)

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertIs(
            self.coordinator.snapshot(handle)[1],
            OperationState.ABORT_PENDING,
        )

    def test_10_post_commit_exception(self):
        handle, _, _ = self.ready()

        abort = self.store.abort_reservation

        def uncertain_abort(*args, **kwargs):
            self.assertEqual(
                abort(*args, **kwargs),
                "ABORTED",
            )

            raise RuntimeError(
                "Simulated post-commit failure"
            )

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=uncertain_abort,
        ):
            with self.assertRaises(RuntimeError):
                self.coordinator.cancel_staged(handle)

        self.assert_blocked(handle)

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

    def test_11_release_before_abort(self):
        handle, _, _ = self.ready()

        key = handle.context.replay_key

        abort = self.store.abort_reservation

        def checked_abort(*args, **kwargs):
            self.assertNotIn(
                key, self.coordinator._candidates
            )

            self.assertNotIn(
                key, self.coordinator._m4_candidates
            )

            self.assertIs(
                self.coordinator._registry.snapshot(
                    handle
                )[1],
                OperationState.ABORT_PENDING,
            )

            return abort(*args, **kwargs)

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=checked_abort,
        ):
            self.assertEqual(
                self.coordinator.cancel_staged(handle),
                "ABORTED",
            )

        self.assert_aborted(handle)

    def test_12_repeated_lifecycle(self):
        for number in range(1, 101):

            handle, _, _ = self.ready(
                number.to_bytes(32, "big")
            )

            self.assertEqual(
                self.coordinator.cancel_staged(handle),
                "ABORTED",
            )

            self.assert_aborted(handle)

        self.assertEqual(
            self.adapter.encap_calls, 100
        )


class TestM4CancellationDelete(
    M4CancellationRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM4CancellationWal(
    M4CancellationRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
