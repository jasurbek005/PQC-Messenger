"""Exact CANCEL_PENDING cancellation ownership regression."""

import unittest

from dataclasses import replace
from types import SimpleNamespace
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


class CancelPendingOwnershipRegression(unittest.TestCase):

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

        self.assertEqual(
            self.registry.cancel(self.handle),
            "WAIT_WORKER",
        )

        self.binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=1,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

        self.assertEqual(
            self.registry.snapshot(self.handle),
            (
                self.binding.state,
                OperationState.CANCEL_PENDING,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            ),
        )

    def cleanup(self, ticket):

        cancel_for_abort(
            self.registry,
            self.handle,
            ticket,
            1,
            binding=self.binding,
        )

    def assert_rejected(
        self,
        ticket,
        message,
        exception=RuntimeError,
    ):

        registry = self.registry
        handle = self.handle

        before = registry.snapshot(handle)

        self.assertIs(
            before[1],
            OperationState.CANCEL_PENDING,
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
                exception, message
            ):
                self.cleanup(ticket)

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

    def test_01_original_ticket(self):

        self.assertIs(
            self.registry.owns_cancel_pending(
                self.handle, self.ticket
            ),
            True,
        )

    def test_02_forged_ticket(self):

        forged = replace(self.ticket)

        self.assertIsNot(forged, self.ticket)

        self.assertIs(
            self.registry.owns_cancel_pending(
                self.handle, forged
            ),
            False,
        )

    def test_03_duck_typed_ticket(self):

        forged = SimpleNamespace(
            context=self.ticket.context,
            generation=self.ticket.generation,
            operation=self.ticket.operation,
            expected_state=self.ticket.expected_state,
            revision=self.ticket.revision,
            deadline_ms=self.ticket.deadline_ms,
        )

        self.assertIs(
            self.registry.owns_cancel_pending(
                self.handle, forged
            ),
            False,
        )

    def test_04_unknown_handle(self):

        self.assertIs(
            self.registry.owns_cancel_pending(
                object(), self.ticket
            ),
            False,
        )

    def test_05_running_status(self):

        context = ContextIdentity(
            Role.INITIATOR,
            b"A" * 1984,
            b"B" * 1984,
            b"D" * 32,
        )

        result, handle = self.registry.register(
            context, 1, 100
        )

        self.assertEqual(result, "REGISTERED")

        ticket = self.registry.issue(
            handle, 101, 1
        )

        self.assertIsNotNone(ticket)

        self.assertIs(
            self.registry.snapshot(handle)[1],
            OperationState.RUNNING,
        )

        self.assertIs(
            self.registry.owns_cancel_pending(
                handle, ticket
            ),
            False,
        )

    def test_06_ready_status(self):

        context = ContextIdentity(
            Role.INITIATOR,
            b"A" * 1984,
            b"B" * 1984,
            b"E" * 32,
        )

        result, handle = self.registry.register(
            context, 1, 100
        )

        self.assertEqual(result, "REGISTERED")

        ticket = self.registry.issue(
            handle, 101, 1
        )

        self.assertIsNotNone(ticket)

        self.assertIs(
            self.registry.complete(
                handle, ticket, 102, 1
            ),
            True,
        )

        self.assertIs(
            self.registry.snapshot(handle)[1],
            OperationState.READY,
        )

        self.assertIs(
            self.registry.owns_cancel_pending(
                handle, ticket
            ),
            False,
        )

        self.assertIs(
            self.registry.owns_ready(
                handle, ticket
            ),
            True,
        )

    def test_07_forged_caller_ticket(self):

        forged = replace(self.ticket)

        self.assertIsNot(forged, self.ticket)

        self.assert_rejected(
            forged,
            "Cancellation CANCEL_PENDING ownership mismatch",
        )

        with self.registry._lock:

            entry = self.registry._find(self.handle)

            self.assertIs(entry.ticket, self.ticket)

    def test_08_replaced_registry_ticket(self):

        forged = replace(self.ticket)

        self.assertIsNot(forged, self.ticket)

        with self.registry._lock:

            entry = self.registry._find(self.handle)

            entry.ticket = forged

        self.assert_rejected(
            self.ticket,
            "Cancellation CANCEL_PENDING ownership mismatch",
        )

        with self.registry._lock:

            entry = self.registry._find(self.handle)

            self.assertIs(entry.ticket, forged)

    def reject_ownership_result(self, value):

        with patch.object(
            self.registry,
            "owns_cancel_pending",
            return_value=value,
        ) as owns:

            self.assert_rejected(
                self.ticket,
                "Cancellation CANCEL_PENDING ownership mismatch",
            )

            owns.assert_called_once_with(
                self.handle, self.ticket
            )

    def test_09_false_ownership(self):

        self.reject_ownership_result(False)

    def test_10_none_ownership(self):

        self.reject_ownership_result(None)

    def test_11_integer_ownership(self):

        self.reject_ownership_result(1)

    def test_12_string_ownership(self):

        self.reject_ownership_result("OK")

    def test_13_ownership_exception(self):

        with patch.object(
            self.registry,
            "owns_cancel_pending",
            side_effect=RuntimeError(
                "Injected ownership failure"
            ),
        ) as owns:

            self.assert_rejected(
                self.ticket,
                "Injected ownership failure",
            )

            owns.assert_called_once_with(
                self.handle, self.ticket
            )

    def test_14_valid_cancellation(self):

        registry = self.registry

        with patch.object(
            registry,
            "owns_cancel_pending",
            wraps=registry.owns_cancel_pending,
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

            self.cleanup(self.ticket)

            owns.assert_called_once_with(
                self.handle, self.ticket
            )

            cancel.assert_called_once_with(
                self.handle
            )

            worker.assert_called_once_with(
                self.handle, self.ticket
            )

            verify.assert_called_once_with(
                self.handle,
                self.binding.state,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            )

        self.assertEqual(
            registry.snapshot(self.handle),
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

            entry = registry._find(self.handle)

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

        self.assertIs(
            registry.verify_abort_binding(
                self.handle,
                self.binding.state,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            ),
            True,
        )


    def test_15_missing_registry_ticket(self):

        with self.registry._lock:

            entry = self.registry._find(self.handle)

            self.assertIsNotNone(entry)
            self.assertIs(entry.ticket, self.ticket)

            entry.ticket = None

        self.assertIs(
            self.registry.owns_cancel_pending(
                self.handle, self.ticket
            ),
            False,
        )

        self.assert_rejected(
            self.ticket,
            "Cancellation CANCEL_PENDING ownership mismatch",
        )

        with self.registry._lock:

            entry = self.registry._find(self.handle)

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

    def test_16_missing_caller_ticket(self):

        self.assert_rejected(
            None,
            "Cancellation ticket mismatch",
        )

        with self.registry._lock:

            entry = self.registry._find(self.handle)

            self.assertIsNotNone(entry)
            self.assertIs(entry.ticket, self.ticket)



if __name__ == "__main__":
    unittest.main(verbosity=2)
