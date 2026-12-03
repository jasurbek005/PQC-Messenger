"""Strict ticket and handle metadata regression.

Research-only fault injection into frozen objects.
"""

import unittest
from unittest.mock import patch

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
    OperationState,
    MAX_REVISION,
    HANDSHAKE_TIMEOUT_MS,
)

from integrated_registry_v1 import ContextRegistry

from integrated_worker_cleanup_v1 import (
    AbortBinding,
    cancel_for_abort,
)


class DerivedInteger(int):
    pass


class TicketMetadataRegression(unittest.TestCase):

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

        self.binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=1,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

    def cleanup(self):
        cancel_for_abort(
            self.registry,
            self.handle,
            self.ticket,
            1,
            binding=self.binding,
        )

    def prepare_ready(self):
        self.assertIs(
            self.registry.complete(
                self.handle,
                self.ticket,
                102,
                1,
            ),
            True,
        )

        self.assertIs(
            self.registry.snapshot(self.handle)[1],
            OperationState.READY,
        )

    def prepare_cancel_pending(self):
        self.assertEqual(
            self.registry.cancel(self.handle),
            "WAIT_WORKER",
        )

        self.assertIs(
            self.registry.snapshot(self.handle)[1],
            OperationState.CANCEL_PENDING,
        )

    def prepare_idle(self):
        registry = ContextRegistry()

        result, handle = registry.register(
            self.context, 1, 100
        )

        self.assertEqual(result, "REGISTERED")

        self.registry = registry
        self.handle = handle
        self.ticket = None

        self.binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=0,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

    def reject_corruption(
        self, target, field, value, message
    ):
        registry = self.registry
        handle = self.handle

        before = registry.snapshot(handle)

        with registry._lock:
            entry = registry._find(handle)
            self.assertIsNotNone(entry)
            retained_entry = entry
            retained_ticket = entry.ticket

        original = getattr(target, field)

        object.__setattr__(target, field, value)

        try:
            self.assertIs(
                getattr(target, field),
                value,
            )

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
                    self.cleanup()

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
                self.assertIs(entry.ticket, retained_ticket)
                self.assertIs(entry.status, before[1])

            self.assertIs(
                getattr(target, field),
                value,
            )

        finally:
            object.__setattr__(
                target, field, original
            )

        self.assertIs(
            getattr(target, field),
            original,
        )

        self.assertEqual(
            registry.snapshot(handle),
            before,
        )

    def reject_ticket(self, field, value, message):
        self.reject_corruption(
            self.ticket,
            field,
            value,
            message,
        )

    def reject_handle(self, value):
        self.reject_corruption(
            self.handle,
            "generation",
            value,
            "Invalid cancellation handle metadata",
        )

    def test_01_generation_bool(self):
        self.reject_ticket(
            "generation",
            True,
            "Invalid cancellation ticket metadata",
        )

    def test_02_generation_float(self):
        self.reject_ticket(
            "generation",
            float(self.ticket.generation),
            "Invalid cancellation ticket metadata",
        )

    def test_03_generation_zero(self):
        self.reject_ticket(
            "generation",
            0,
            "Cancellation ticket metadata out of range",
        )

    def test_04_generation_overflow(self):
        self.reject_ticket(
            "generation",
            MAX_REVISION + 1,
            "Cancellation ticket metadata out of range",
        )

    def test_05_operation_bool(self):
        self.reject_ticket(
            "operation",
            True,
            "Invalid cancellation ticket metadata",
        )

    def test_06_operation_float(self):
        self.reject_ticket(
            "operation",
            float(self.ticket.operation),
            "Invalid cancellation ticket metadata",
        )

    def test_07_operation_zero(self):
        self.reject_ticket(
            "operation",
            0,
            "Cancellation ticket metadata out of range",
        )

    def test_08_operation_overflow(self):
        self.reject_ticket(
            "operation",
            MAX_REVISION + 1,
            "Cancellation ticket metadata out of range",
        )

    def test_09_revision_bool(self):
        self.reject_ticket(
            "revision",
            True,
            "Invalid cancellation ticket metadata",
        )

    def test_10_revision_float(self):
        self.reject_ticket(
            "revision",
            float(self.ticket.revision),
            "Invalid cancellation ticket metadata",
        )

    def test_11_revision_zero(self):
        self.reject_ticket(
            "revision",
            0,
            "Cancellation ticket metadata out of range",
        )

    def test_12_revision_overflow(self):
        self.reject_ticket(
            "revision",
            MAX_REVISION + 1,
            "Cancellation ticket metadata out of range",
        )

    def test_13_deadline_ms_bool(self):
        self.reject_ticket(
            "deadline_ms",
            True,
            "Invalid cancellation ticket metadata",
        )

    def test_14_deadline_ms_float(self):
        self.reject_ticket(
            "deadline_ms",
            float(self.ticket.deadline_ms),
            "Invalid cancellation ticket metadata",
        )

    def test_15_deadline_ms_zero(self):
        self.reject_ticket(
            "deadline_ms",
            0,
            "Cancellation ticket metadata out of range",
        )

    def test_16_deadline_ms_overflow(self):
        self.reject_ticket(
            "deadline_ms",
            MAX_REVISION + 1,
            "Cancellation ticket metadata out of range",
        )

    def test_17_ticket_context_type(self):
        self.reject_ticket(
            "context",
            object(),
            "Invalid cancellation ticket metadata",
        )

    def test_18_ticket_state_type(self):
        self.reject_ticket(
            "expected_state",
            "IDLE",
            "Invalid cancellation ticket metadata",
        )

    def test_19_handle_generation_bool(self):
        self.reject_handle(True)

    def test_20_handle_generation_float(self):
        self.reject_handle(
            float(self.handle.generation)
        )

    def test_21_handle_generation_zero(self):
        self.reject_handle(0)

    def test_22_handle_generation_overflow(self):
        self.reject_handle(MAX_REVISION + 1)

    def test_23_integer_subclass(self):
        for field in (
            "generation",
            "operation",
            "revision",
            "deadline_ms",
        ):
            with self.subTest(field=field):
                self.reject_ticket(
                    field,
                    DerivedInteger(
                        getattr(self.ticket, field)
                    ),
                    "Invalid cancellation ticket metadata",
                )

    def test_24_ready_ticket_corruption(self):
        self.prepare_ready()

        self.reject_ticket(
            "revision",
            True,
            "Invalid cancellation ticket metadata",
        )

    def test_25_cancel_pending_corruption(self):
        self.prepare_cancel_pending()

        self.reject_ticket(
            "operation",
            True,
            "Invalid cancellation ticket metadata",
        )

    def test_26_idle_handle_corruption(self):
        self.prepare_idle()

        self.reject_handle(True)

    def test_27_abort_pending_handle_corruption(self):
        self.prepare_idle()
        self.cleanup()

        self.assertIs(
            self.registry.owns_abort_pending(
                self.handle
            ),
            True,
        )

        self.reject_handle(True)

    def assert_valid(self, worker_required):
        registry = self.registry
        handle = self.handle
        binding = self.binding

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

            self.cleanup()

            cancel.assert_called_once_with(handle)

            if worker_required:
                worker.assert_called_once_with(
                    handle, self.ticket
                )
            else:
                worker.assert_not_called()

            verify.assert_called_once_with(
                handle,
                binding.state,
                binding.operation,
                binding.revision,
                binding.deadline,
            )

        self.assertEqual(
            registry.snapshot(handle),
            (
                binding.state,
                OperationState.ABORT_PENDING,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        self.assertIs(
            registry.owns_abort_pending(handle),
            True,
        )

        with registry._lock:
            entry = registry._find(handle)
            self.assertIsNone(entry.ticket)

        self.assertIs(
            registry.verify_abort_binding(
                handle,
                binding.state,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
            True,
        )

        self.assertEqual(registry.count(), 1)

    def test_28_valid_running(self):
        self.assert_valid(worker_required=True)

    def test_29_valid_ready(self):
        self.prepare_ready()
        self.assert_valid(worker_required=False)

    def test_30_valid_cancel_pending(self):
        self.prepare_cancel_pending()
        self.assert_valid(worker_required=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
