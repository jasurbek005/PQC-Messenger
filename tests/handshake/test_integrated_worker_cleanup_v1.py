"""Strict worker cancellation contract regression."""

import unittest

from unittest.mock import patch

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
    OperationState,
    HANDSHAKE_TIMEOUT_MS,
)

from integrated_registry_v1 import ContextRegistry

from integrated_worker_cleanup_v1 import (
    AbortBinding,
    cancel_for_abort,
)


class WorkerCleanupRegression(unittest.TestCase):

    def setUp(self):
        self.registry = ContextRegistry()

        self.context = ContextIdentity(
            Role.INITIATOR,
            b"A" * 1984,
            b"B" * 1984,
            b"C" * 32,
        )

        result, self.handle = self.registry.register(
            self.context, 1, 100
        )

        self.assertEqual(result, "REGISTERED")

        self.ticket = self.registry.issue(
            self.handle, 101, 1
        )

        self.assertIsNotNone(self.ticket)

    def cleanup(self):
        cancel_for_abort(
            self.registry,
            self.handle,
            self.ticket,
            1,
            binding=self.make_binding(),
        )

    def assert_pending(self):
        snapshot = self.registry.snapshot(self.handle)

        self.assertIs(
            snapshot[1],
            OperationState.CANCEL_PENDING,
        )

        self.assertEqual(self.registry.count(), 1)

    def reject_ack(self, value, message):
        with patch.object(
            self.registry,
            "worker_returned",
            return_value=value,
        ) as worker:

            with self.assertRaisesRegex(
                RuntimeError, message
            ):
                self.cleanup()

            worker.assert_called_once_with(
                self.handle, self.ticket
            )

        self.assert_pending()

    def test_01_valid_acknowledgement(self):
        self.cleanup()

        self.assertEqual(
            self.registry.snapshot(self.handle),
            (
                ProtocolState.IDLE,
                OperationState.ABORT_PENDING,
                self.ticket.operation,
                1,
                self.ticket.deadline_ms,
            ),
        )

    def test_02_false(self):
        self.reject_ack(
            False, "Worker acknowledgement failed"
        )

    def test_03_none(self):
        self.reject_ack(
            None, "Worker acknowledgement failed"
        )

    def test_04_integer(self):
        self.reject_ack(
            1, "Worker acknowledgement failed"
        )

    def test_05_string(self):
        self.reject_ack(
            "OK", "Worker acknowledgement failed"
        )

    def test_06_false_success(self):
        self.reject_ack(
            True, "Abort state mismatch"
        )

    def test_07_exception(self):
        with patch.object(
            self.registry,
            "worker_returned",
            side_effect=RuntimeError(
                "Injected worker failure"
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Injected worker failure",
            ):
                self.cleanup()

        self.assert_pending()

    def test_08_missing_ticket(self):
        with self.assertRaisesRegex(
            RuntimeError,
            "Cancellation ticket mismatch",
        ):
            cancel_for_abort(
                self.registry,
                self.handle,
                None,
                1,
                binding=self.make_binding(),
            )

    def test_09_acknowledgement_bypass(self):
        with patch.object(
            self.registry,
            "cancel",
            return_value="ABORT_PENDING",
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Worker acknowledgement bypassed",
            ):
                self.cleanup()

    def test_10_operation_mismatch(self):
        original = self.registry.worker_returned

        def corrupted_ack(handle, ticket):
            result = original(handle, ticket)

            entry = self.registry._entries[
                handle.context.replay_key
            ]

            entry.operation += 1
            return result

        with patch.object(
            self.registry,
            "worker_returned",
            side_effect=corrupted_ack,
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Abort state mismatch",
            ):
                self.cleanup()



    def make_binding(self, **changes):
        values = {
            "state": ProtocolState.IDLE,
            "operation": 1,
            "revision": 1,
            "deadline": 100 + HANDSHAKE_TIMEOUT_MS,
        }

        values.update(changes)

        return AbortBinding(**values)

    def cleanup_with_binding(self, binding):
        cancel_for_abort(
            self.registry,
            self.handle,
            self.ticket,
            1,
            binding=binding,
        )

    def assert_binding_rejected(self, binding, message):
        before = self.registry.snapshot(self.handle)

        self.assertIs(
            before[1],
            OperationState.RUNNING,
        )

        with patch.object(
            self.registry,
            "cancel",
            wraps=self.registry.cancel,
        ) as cancel, patch.object(
            self.registry,
            "worker_returned",
            wraps=self.registry.worker_returned,
        ) as worker:

            with self.assertRaisesRegex(
                RuntimeError, message
            ):
                self.cleanup_with_binding(binding)

            cancel.assert_not_called()
            worker.assert_not_called()

        self.assertEqual(
            self.registry.snapshot(self.handle),
            before,
        )

        self.assertEqual(self.registry.count(), 1)

        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIsNotNone(entry)
            self.assertIs(entry.ticket, self.ticket)

    def test_11_valid_binding(self):
        binding = self.make_binding()

        with patch.object(
            self.registry,
            "cancel",
            wraps=self.registry.cancel,
        ) as cancel, patch.object(
            self.registry,
            "worker_returned",
            wraps=self.registry.worker_returned,
        ) as worker:

            self.cleanup_with_binding(binding)

            cancel.assert_called_once_with(
                self.handle
            )

            worker.assert_called_once_with(
                self.handle, self.ticket
            )

        self.assertEqual(
            self.registry.snapshot(self.handle),
            (
                binding.state,
                OperationState.ABORT_PENDING,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        self.assertIs(
            self.registry.verify_abort_binding(
                self.handle,
                binding.state,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
            True,
        )

        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

    def test_12_protocol_state_mismatch(self):
        self.assert_binding_rejected(
            self.make_binding(
                state=ProtocolState.WAIT_M2
            ),
            "Caller cancellation binding mismatch",
        )

    def test_13_operation_id_mismatch(self):
        self.assert_binding_rejected(
            self.make_binding(
                operation=self.ticket.operation + 1
            ),
            "Caller cancellation binding mismatch",
        )

    def test_14_revision_mismatch(self):
        self.assert_binding_rejected(
            self.make_binding(revision=2),
            "Caller cancellation binding mismatch",
        )

    def test_15_deadline_mismatch(self):
        self.assert_binding_rejected(
            self.make_binding(
                deadline=self.ticket.deadline_ms + 1
            ),
            "Caller cancellation binding mismatch",
        )

    def test_16_invalid_binding_object(self):
        self.assert_binding_rejected(
            object(),
            "Invalid cancellation binding",
        )

    def test_17_boolean_operation_id(self):
        self.assert_binding_rejected(
            self.make_binding(operation=True),
            "Invalid cancellation binding",
        )

    def test_18_boolean_revision(self):
        self.assert_binding_rejected(
            self.make_binding(revision=True),
            "Invalid cancellation binding",
        )

    def test_19_boolean_deadline(self):
        self.assert_binding_rejected(
            self.make_binding(deadline=True),
            "Invalid cancellation binding",
        )

    def test_20_invalid_protocol_state_type(self):
        self.assert_binding_rejected(
            self.make_binding(state="IDLE"),
            "Invalid cancellation binding",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
