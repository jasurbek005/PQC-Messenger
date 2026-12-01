"""Responder worker acknowledgement security regression.

Logical ownership checks using synthetic cryptography.
"""

import unittest

from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from test_integrated_receive_m3_adversarial_v1 import (
    M3AdversarialRegression,
)


class WorkerReturnRegression:

    setUp = M3AdversarialRegression.setUp
    stage = M3AdversarialRegression.stage
    receive = M3AdversarialRegression.receive

    assert_blocked = (
        M3AdversarialRegression.assert_blocked
    )

    assert_no_installation = (
        M3AdversarialRegression.assert_no_installation
    )

    def assert_retained(self, handle, original):

        key = handle.context.replay_key

        self.assert_blocked(handle)

        self.assertIs(
            self.coordinator._candidates[key],
            original,
        )

        self.assertNotIn(
            key,
            self.coordinator._m4_candidates,
        )

        self.assertEqual(
            self.coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        snapshot = self.coordinator.snapshot(handle)

        self.assertIs(
            snapshot[0],
            ProtocolState.WAIT_M3,
        )

        self.assertIs(
            snapshot[1],
            OperationState.CANCEL_PENDING,
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assert_no_installation()

    def check_acknowledgement(self, value, message):

        handle, original, third = self.stage()

        registry = self.coordinator._registry

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=RuntimeError(
                "Injected builder failure"
            ),
        ), patch.object(
            registry,
            "worker_returned",
            return_value=value,
        ) as worker, patch.object(
            self.store,
            "abort_reservation",
        ) as abort:

            with self.assertRaisesRegex(
                RuntimeError,
                message,
            ):
                self.receive(handle, third)

            worker.assert_called_once()
            abort.assert_not_called()

        self.assert_retained(handle, original)

    def test_01_worker_return_false(self):

        self.check_acknowledgement(
            False,
            "Worker acknowledgement failed",
        )

    def test_02_worker_return_wrong_type(self):

        self.check_acknowledgement(
            1,
            "Worker acknowledgement failed",
        )

    def test_03_worker_return_exception(self):

        handle, original, third = self.stage()

        registry = self.coordinator._registry

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=RuntimeError(
                "Injected builder failure"
            ),
        ), patch.object(
            registry,
            "worker_returned",
            side_effect=RuntimeError(
                "Injected acknowledgement failure"
            ),
        ) as worker, patch.object(
            self.store,
            "abort_reservation",
        ) as abort:

            with self.assertRaisesRegex(
                RuntimeError,
                "Injected acknowledgement failure",
            ):
                self.receive(handle, third)

            worker.assert_called_once()
            abort.assert_not_called()

        self.assert_retained(handle, original)

    def test_04_false_success_acknowledgement(self):

        self.check_acknowledgement(
            True,
            "Abort state mismatch",
        )

    def test_05_retirement_failure(self):

        handle, _, third = self.stage()

        registry = self.coordinator._registry

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=RuntimeError(
                "Injected builder failure"
            ),
        ), patch.object(
            registry,
            "retire_aborted",
            return_value="NOT_DURABLY_ABORTED",
        ) as retire:

            with self.assertRaisesRegex(
                RuntimeError,
                "Registry retirement unresolved",
            ):
                self.receive(handle, third)

            retire.assert_called_once()

        self.assert_blocked(handle)

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertIs(
            self.coordinator.snapshot(handle)[1],
            OperationState.ABORT_PENDING,
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assert_no_installation()


class TestWorkerReturnDelete(
    WorkerReturnRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestWorkerReturnWal(
    WorkerReturnRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
