"""ABORT_PENDING metadata adversarial regression.

Research-only fault injection.
Post-mutation rejection does not imply rollback.
"""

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


class DerivedString(str):
    pass


class DerivedInteger(int):
    pass


class AbortMetadataRegression(unittest.TestCase):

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

        self.expected = (
            self.binding.state,
            OperationState.ABORT_PENDING,
            self.binding.operation,
            self.binding.revision,
            self.binding.deadline,
        )

        self.cleanup(self.ticket)

        self.assertEqual(
            self.registry.snapshot(self.handle),
            self.expected,
        )

        self.assertIs(self.verify(), True)

    def cleanup(self, ticket=None):
        cancel_for_abort(
            self.registry,
            self.handle,
            ticket,
            1,
            binding=self.binding,
        )

    def verify(self, **changes):
        values = {
            "state": self.binding.state,
            "operation": self.binding.operation,
            "revision": self.binding.revision,
            "deadline": self.binding.deadline,
        }

        values.update(changes)

        return self.registry.verify_abort_binding(
            self.handle,
            values["state"],
            values["operation"],
            values["revision"],
            values["deadline"],
        )

    def assert_rejected(self, message, ticket=None):
        registry = self.registry
        handle = self.handle

        before = registry.snapshot(handle)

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
            self.assertIs(entry.ticket, retained_ticket)
            self.assertIs(entry.status, before[1])

    def reject_hidden(self, value):
        with self.registry._lock:
            entry = self.registry._find(self.handle)
            entry.ticket = value

        self.assertIs(
            self.registry.owns_abort_pending(
                self.handle
            ),
            False,
        )

        self.assertIs(self.verify(), False)

        self.assert_rejected(
            "Cancellation ABORT_PENDING ownership mismatch"
        )

        with self.registry._lock:
            entry = self.registry._find(self.handle)
            self.assertIs(entry.ticket, value)

    def reject_caller(self, value):
        self.assert_rejected(
            "Cancellation ABORT_PENDING caller ticket mismatch",
            ticket=value,
        )

    def reject_ownership(self, value):
        with patch.object(
            self.registry,
            "owns_abort_pending",
            return_value=value,
        ) as owns:

            self.assert_rejected(
                "Cancellation ABORT_PENDING ownership mismatch"
            )

            owns.assert_called_once_with(self.handle)

    def reject_status(self, status):
        with self.registry._lock:
            entry = self.registry._find(self.handle)
            entry.status = status

        self.assert_rejected(
            "Invalid cancellation operation status"
        )

    def reject_final(self, value):
        registry = self.registry
        handle = self.handle

        before = registry.snapshot(handle)

        with patch.object(
            registry,
            "snapshot",
            side_effect=[before, value],
        ) as snapshot, patch.object(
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
                RuntimeError,
                "Abort state mismatch",
            ):
                self.cleanup()

            self.assertEqual(snapshot.call_count, 2)
            cancel.assert_called_once_with(handle)
            worker.assert_not_called()
            verify.assert_not_called()

        self.assertEqual(
            registry.snapshot(handle),
            before,
        )

        self.assertIs(self.verify(), True)

    def reject_final_field(self, index, value):
        snapshot = list(self.expected)
        snapshot[index] = value
        self.reject_final(tuple(snapshot))

    def reject_stored(self, field, value):
        registry = self.registry

        with registry._lock:
            entry = registry._find(self.handle)
            original = getattr(entry, field)
            setattr(entry, field, value)

        try:
            self.assertIs(self.verify(), False)

            with registry._lock:
                current = registry._find(self.handle)
                self.assertIs(current, entry)
                self.assertIs(
                    getattr(current, field),
                    value,
                )
                self.assertIsNone(current.ticket)

        finally:
            with registry._lock:
                setattr(entry, field, original)

        self.assertIs(self.verify(), True)

    def reject_result(self, value):
        registry = self.registry

        with patch.object(
            registry,
            "cancel",
            return_value=value,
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
                RuntimeError,
                "Cancellation unresolved",
            ):
                self.cleanup()

            cancel.assert_called_once_with(self.handle)
            worker.assert_not_called()
            verify.assert_not_called()

        self.assertEqual(
            registry.snapshot(self.handle),
            self.expected,
        )

        self.assertIs(self.verify(), True)

    def test_01_hidden_original_ticket(self):
        self.reject_hidden(self.ticket)

    def test_02_hidden_object(self):
        self.reject_hidden(object())

    def test_03_hidden_boolean(self):
        self.reject_hidden(False)

    def test_04_hidden_integer(self):
        self.reject_hidden(0)

    def test_05_caller_original_ticket(self):
        self.reject_caller(self.ticket)

    def test_06_caller_object(self):
        self.reject_caller(object())

    def test_07_caller_boolean(self):
        self.reject_caller(False)

    def test_08_ownership_false(self):
        self.reject_ownership(False)

    def test_09_ownership_none(self):
        self.reject_ownership(None)

    def test_10_ownership_integer(self):
        self.reject_ownership(1)

    def test_11_ownership_string(self):
        self.reject_ownership("OK")

    def test_12_ownership_exception(self):
        with patch.object(
            self.registry,
            "owns_abort_pending",
            side_effect=RuntimeError(
                "Injected ownership failure"
            ),
        ):
            self.assert_rejected(
                "Injected ownership failure"
            )

    def test_13_queued(self):
        self.reject_status(OperationState.QUEUED)

    def test_14_committing(self):
        self.reject_status(OperationState.COMMITTING)

    def test_15_recovery_required(self):
        self.reject_status(OperationState.RECOVERY_REQUIRED)

    def test_16_terminal(self):
        self.reject_status(OperationState.TERMINAL)

    def test_17_final_none(self):
        self.reject_final(None)

    def test_18_final_list(self):
        self.reject_final(list(self.expected))

    def test_19_final_short(self):
        self.reject_final(self.expected[:-1])

    def test_20_final_state(self):
        self.reject_final_field(0, "IDLE")

    def test_21_final_status(self):
        self.reject_final_field(1, "ABORT_PENDING")

    def test_22_final_operation_bool(self):
        self.reject_final_field(2, True)

    def test_23_final_revision_bool(self):
        self.reject_final_field(3, True)

    def test_24_final_deadline_float(self):
        self.reject_final_field(4, float(self.expected[4]))

    def test_25_expected_operation_bool(self):
        self.assertIs(self.verify(operation=True), False)

    def test_26_expected_operation_float(self):
        self.assertIs(self.verify(operation=1.0), False)

    def test_27_expected_revision_bool(self):
        self.assertIs(self.verify(revision=True), False)

    def test_28_expected_revision_float(self):
        self.assertIs(self.verify(revision=1.0), False)

    def test_29_expected_deadline_float(self):
        self.assertIs(self.verify(deadline=float(self.expected[4])), False)

    def test_30_expected_state_string(self):
        self.assertIs(self.verify(state="IDLE"), False)

    def test_31_stored_operation_bool(self):
        self.reject_stored("operation", True)

    def test_32_stored_operation_float(self):
        self.reject_stored("operation", 1.0)

    def test_33_stored_revision_bool(self):
        self.reject_stored("revision", True)

    def test_34_stored_revision_float(self):
        self.reject_stored("revision", 1.0)

    def test_35_stored_deadline_float(self):
        self.reject_stored("deadline_ms", float(self.expected[4]))

    def test_36_stored_revision_subclass(self):
        self.reject_stored("revision", DerivedInteger(1))

    def test_37_result_none(self):
        self.reject_result(None)

    def test_38_result_boolean(self):
        self.reject_result(True)

    def test_39_result_integer(self):
        self.reject_result(1)

    def test_40_result_string_subclass(self):
        self.reject_result(DerivedString("ABORT_PENDING"))

    def test_41_valid_abort_pending(self):
        registry = self.registry

        with patch.object(
            registry,
            "owns_abort_pending",
            wraps=registry.owns_abort_pending,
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

            owns.assert_called_once_with(self.handle)
            cancel.assert_called_once_with(self.handle)
            worker.assert_not_called()

            verify.assert_called_once_with(
                self.handle,
                self.binding.state,
                self.binding.operation,
                self.binding.revision,
                self.binding.deadline,
            )

        self.assertEqual(
            registry.snapshot(self.handle),
            self.expected,
        )

        self.assertIs(self.verify(), True)

    def test_42_repeated_cancellation(self):
        registry = self.registry

        with registry._lock:
            retained = registry._find(self.handle)

        for attempt in range(10):
            with self.subTest(attempt=attempt):
                self.cleanup()

                self.assertEqual(
                    registry.snapshot(self.handle),
                    self.expected,
                )

                self.assertIs(self.verify(), True)
                self.assertEqual(registry.count(), 1)

                with registry._lock:
                    entry = registry._find(self.handle)
                    self.assertIs(entry, retained)
                    self.assertIsNone(entry.ticket)


if __name__ == "__main__":
    unittest.main(verbosity=2)
