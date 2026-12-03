"""Adversarial cancellation snapshot metadata tests.

Research-only fault injection.
No production security or physical zeroization claim.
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


class DerivedSnapshot(tuple):
    pass


class SnapshotMetadataRegression(unittest.TestCase):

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
            ProtocolState.IDLE,
            OperationState.RUNNING,
            1,
            1,
            100 + HANDSHAKE_TIMEOUT_MS,
        )

        self.assertEqual(
            self.registry.snapshot(self.handle),
            self.expected,
        )

    def cleanup(self, revision=1):
        cancel_for_abort(
            self.registry,
            self.handle,
            self.ticket,
            revision,
            binding=self.binding,
        )

    def assert_rejected(
        self, snapshot, message, revision=1
    ):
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
            "snapshot",
            return_value=snapshot,
        ) as read, patch.object(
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
                self.cleanup(revision)

            read.assert_called_once_with(handle)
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
            self.assertIs(entry.ticket, self.ticket)
            self.assertIs(
                entry.status,
                OperationState.RUNNING,
            )

    def reject_field(self, index, value, message):
        snapshot = list(self.expected)
        snapshot[index] = value

        self.assert_rejected(
            tuple(snapshot),
            message,
        )

    def test_01_none_snapshot(self):
        self.assert_rejected(
            None,
            "Cancellation snapshot unresolved",
        )

    def test_02_list_snapshot(self):
        self.assert_rejected(
            list(self.expected),
            "Cancellation snapshot unresolved",
        )

    def test_03_wrong_snapshot_length(self):
        for snapshot in (
            (),
            self.expected[:-1],
            self.expected + (None,),
        ):
            with self.subTest(snapshot=snapshot):
                self.assert_rejected(
                    snapshot,
                    "Cancellation snapshot unresolved",
                )

    def test_04_tuple_subclass(self):
        self.assert_rejected(
            DerivedSnapshot(self.expected),
            "Cancellation snapshot unresolved",
        )

    def test_05_state_string(self):
        self.reject_field(
            0,
            "IDLE",
            "Invalid cancellation snapshot metadata",
        )

    def test_06_status_string(self):
        self.reject_field(
            1,
            "RUNNING",
            "Invalid cancellation snapshot metadata",
        )

    def test_07_operation_bool(self):
        self.reject_field(
            2,
            True,
            "Invalid cancellation snapshot metadata",
        )

    def test_08_operation_float(self):
        self.reject_field(
            2,
            1.0,
            "Invalid cancellation snapshot metadata",
        )

    def test_09_revision_bool(self):
        self.reject_field(
            3,
            True,
            "Invalid cancellation snapshot metadata",
        )

    def test_10_revision_float(self):
        self.reject_field(
            3,
            1.0,
            "Invalid cancellation snapshot metadata",
        )

    def test_11_deadline_bool(self):
        self.reject_field(
            4,
            True,
            "Invalid cancellation snapshot metadata",
        )

    def test_12_deadline_float(self):
        self.reject_field(
            4,
            float(self.expected[4]),
            "Invalid cancellation snapshot metadata",
        )

    def test_13_negative_operation(self):
        self.reject_field(
            2,
            -1,
            "Cancellation snapshot metadata out of range",
        )

    def test_14_operation_overflow(self):
        self.reject_field(
            2,
            MAX_REVISION + 1,
            "Cancellation snapshot metadata out of range",
        )

    def test_15_zero_revision(self):
        self.reject_field(
            3,
            0,
            "Cancellation snapshot metadata out of range",
        )

    def test_16_revision_overflow(self):
        self.reject_field(
            3,
            MAX_REVISION + 1,
            "Cancellation snapshot metadata out of range",
        )

    def test_17_zero_deadline(self):
        self.reject_field(
            4,
            0,
            "Cancellation snapshot metadata out of range",
        )

    def test_18_deadline_overflow(self):
        self.reject_field(
            4,
            MAX_REVISION + 1,
            "Cancellation snapshot metadata out of range",
        )

    def test_19_caller_revision_bool(self):
        self.assert_rejected(
            self.expected,
            "Invalid cancellation caller revision",
            revision=True,
        )

    def test_20_caller_revision_float(self):
        self.assert_rejected(
            self.expected,
            "Invalid cancellation caller revision",
            revision=1.0,
        )

    def test_21_caller_revision_zero(self):
        self.assert_rejected(
            self.expected,
            "Invalid cancellation caller revision",
            revision=0,
        )

    def test_22_caller_revision_overflow(self):
        self.assert_rejected(
            self.expected,
            "Invalid cancellation caller revision",
            revision=MAX_REVISION + 1,
        )

    def test_23_valid_running_cancellation(self):
        registry = self.registry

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

            cancel.assert_called_once_with(self.handle)

            worker.assert_called_once_with(
                self.handle,
                self.ticket,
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
                ProtocolState.IDLE,
                OperationState.ABORT_PENDING,
                1,
                1,
                self.binding.deadline,
            ),
        )

        with registry._lock:
            entry = registry._find(self.handle)
            self.assertIsNone(entry.ticket)

        self.assertTrue(
            registry.owns_abort_pending(self.handle)
        )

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

        self.assertEqual(registry.count(), 1)

    def test_24_valid_idle_cancellation(self):
        registry = ContextRegistry()

        result, handle = registry.register(
            self.context, 1, 100
        )

        self.assertEqual(result, "REGISTERED")

        binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=0,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

        self.assertIs(
            registry.owns_idle(handle),
            True,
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

            cancel_for_abort(
                registry,
                handle,
                None,
                1,
                binding=binding,
            )

            cancel.assert_called_once_with(handle)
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
                ProtocolState.IDLE,
                OperationState.ABORT_PENDING,
                0,
                1,
                binding.deadline,
            ),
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
