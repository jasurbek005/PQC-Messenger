"""Strict IDLE cancellation ownership regression."""

import unittest

from dataclasses import replace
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


class IdleOwnershipRegression(unittest.TestCase):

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

        self.binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=0,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

        self.assertEqual(
            self.registry.snapshot(self.handle),
            (
                self.binding.state,
                OperationState.IDLE,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            ),
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            True,
        )

    def cleanup(self, ticket=None):

        cancel_for_abort(
            self.registry,
            self.handle,
            ticket,
            self.binding.revision,
            binding=self.binding,
        )

    def issue_ticket(self):

        ticket = self.registry.issue(
            self.handle, 101, 1
        )

        self.assertIsNotNone(ticket)

        return ticket

    def foreign_ticket(self):

        registry = ContextRegistry()

        context = ContextIdentity(
            Role.INITIATOR,
            b"A" * 1984,
            b"B" * 1984,
            b"D" * 32,
        )

        result, handle = registry.register(
            context, 1, 100
        )

        self.assertEqual(result, "REGISTERED")

        ticket = registry.issue(
            handle, 101, 1
        )

        self.assertIsNotNone(ticket)

        return ticket

    def assert_rejected(
        self,
        caller_ticket,
        message,
    ):

        registry = self.registry
        handle = self.handle

        before = registry.snapshot(handle)

        self.assertIs(
            before[1],
            OperationState.IDLE,
        )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)

            retained_entry = entry
            retained_ticket = entry.ticket

        with patch.object(
            registry,
            "cancel",
            wraps=registry.cancel,
        ) as cancel, patch.object(
            registry,
            "worker_returned",
            wraps=registry.worker_returned,
        ) as worker, patch.object(
            registry,
            "verify_abort_binding",
            wraps=registry.verify_abort_binding,
        ) as verify:

            with self.assertRaisesRegex(
                RuntimeError, message
            ):

                self.cleanup(caller_ticket)

            cancel.assert_not_called()
            worker.assert_not_called()
            verify.assert_not_called()

        self.assertEqual(
            registry.snapshot(handle),
            before,
        )

        self.assertEqual(registry.count(), 1)

        with registry._lock:

            entry = registry._find(handle)

            self.assertIs(entry, retained_entry)

            self.assertIs(
                entry.ticket,
                retained_ticket,
            )

            self.assertIs(
                entry.status,
                OperationState.IDLE,
            )

    def reject_hidden_ticket(self, hidden):

        self.assertIsNotNone(hidden)

        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

            entry.ticket = hidden

        self.assertIs(
            self.registry.owns_idle(self.handle),
            False,
        )

        self.assert_rejected(
            None,
            "Cancellation IDLE ownership mismatch",
        )

        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            self.assertIs(entry.ticket, hidden)

    def reject_caller_ticket(self, ticket):

        self.assertIsNotNone(ticket)

        with patch.object(
            self.registry,
            "owns_idle",
            wraps=self.registry.owns_idle,
        ) as owns:

            self.assert_rejected(
                ticket,
                "Cancellation IDLE caller ticket mismatch",
            )

            owns.assert_not_called()

        self.assertIs(
            self.registry.owns_idle(self.handle),
            True,
        )

    def reject_ownership_result(self, value):

        with patch.object(
            self.registry,
            "owns_idle",
            return_value=value,
        ) as owns:

            self.assert_rejected(
                None,
                "Cancellation IDLE ownership mismatch",
            )

            owns.assert_called_once_with(
                self.handle
            )

    def test_01_clean_idle(self):

        self.assertIs(
            self.registry.owns_idle(self.handle),
            True,
        )

    def test_02_unknown_handle(self):

        self.assertIs(
            self.registry.owns_idle(object()),
            False,
        )

    def test_03_forged_handle(self):

        forged = replace(self.handle)

        self.assertIsNot(forged, self.handle)

        self.assertIs(
            self.registry.owns_idle(forged),
            False,
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            True,
        )

    def test_04_running_status(self):

        self.issue_ticket()

        self.assertIs(
            self.registry.snapshot(self.handle)[1],
            OperationState.RUNNING,
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            False,
        )

    def test_05_ready_status(self):

        ticket = self.issue_ticket()

        self.assertIs(
            self.registry.complete(
                self.handle, ticket, 102, 1
            ),
            True,
        )

        self.assertIs(
            self.registry.snapshot(self.handle)[1],
            OperationState.READY,
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            False,
        )

    def test_06_cancel_pending_status(self):

        self.issue_ticket()

        self.assertEqual(
            self.registry.cancel(self.handle),
            "WAIT_WORKER",
        )

        self.assertIs(
            self.registry.snapshot(self.handle)[1],
            OperationState.CANCEL_PENDING,
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            False,
        )

    def test_07_abort_pending_status(self):

        self.assertEqual(
            self.registry.cancel(self.handle),
            "ABORT_PENDING",
        )

        self.assertIs(
            self.registry.snapshot(self.handle)[1],
            OperationState.ABORT_PENDING,
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            False,
        )

    def test_08_hidden_original_ticket(self):

        ticket = self.issue_ticket()

        self.assertIs(
            self.registry.complete(
                self.handle, ticket, 102, 1
            ),
            True,
        )

        # Simulate an inconsistent registry state.
        # Preserve the issued ticket but change status.
        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            self.assertIs(entry.ticket, ticket)

            entry.status = OperationState.IDLE

        self.binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=1,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

        self.assertIs(
            self.registry.owns_idle(self.handle),
            False,
        )

        self.assert_rejected(
            None,
            "Cancellation IDLE ownership mismatch",
        )

        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            self.assertIs(entry.ticket, ticket)

    def test_09_hidden_forged_ticket(self):

        original = self.foreign_ticket()

        forged = replace(original)

        self.assertIsNot(forged, original)

        self.reject_hidden_ticket(forged)

    def test_10_hidden_arbitrary_object(self):

        self.reject_hidden_ticket(object())

    def test_11_hidden_boolean_ticket(self):

        self.reject_hidden_ticket(False)

    def test_12_unexpected_caller_ticket(self):

        self.reject_caller_ticket(
            self.foreign_ticket()
        )

    def test_13_unexpected_caller_object(self):

        self.reject_caller_ticket(object())

    def test_14_unexpected_caller_boolean(self):

        self.reject_caller_ticket(False)

    def test_15_false_ownership(self):

        self.reject_ownership_result(False)

    def test_16_none_ownership(self):

        self.reject_ownership_result(None)

    def test_17_integer_ownership(self):

        self.reject_ownership_result(1)

    def test_18_string_ownership(self):

        self.reject_ownership_result("OK")

    def test_19_ownership_exception(self):

        with patch.object(
            self.registry,
            "owns_idle",
            side_effect=RuntimeError(
                "Injected IDLE ownership failure"
            ),
        ) as owns:

            self.assert_rejected(
                None,
                "Injected IDLE ownership failure",
            )

            owns.assert_called_once_with(
                self.handle
            )

    def test_20_valid_cancellation(self):

        registry = self.registry
        handle = self.handle

        with patch.object(
            registry,
            "owns_idle",
            wraps=registry.owns_idle,
        ) as owns, patch.object(
            registry,
            "cancel",
            wraps=registry.cancel,
        ) as cancel, patch.object(
            registry,
            "worker_returned",
            wraps=registry.worker_returned,
        ) as worker, patch.object(
            registry,
            "verify_abort_binding",
            wraps=registry.verify_abort_binding,
        ) as verify:

            self.cleanup()

            owns.assert_called_once_with(handle)

            cancel.assert_called_once_with(handle)

            worker.assert_not_called()

            verify.assert_called_once_with(
                handle,
                self.binding.state,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            )

        self.assertEqual(
            registry.snapshot(handle),
            (
                self.binding.state,
                OperationState.ABORT_PENDING,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            ),
        )

        self.assertEqual(registry.count(), 1)

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

        self.assertIs(
            registry.verify_abort_binding(
                handle,
                self.binding.state,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            ),
            True,
        )

        self.assertIs(
            registry.owns_idle(handle),
            False,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
