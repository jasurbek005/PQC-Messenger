"""Adversarial regression for independent IDLE verification."""

import unittest

from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
    OperationState,
    HANDSHAKE_TIMEOUT_MS,
    MAX_REVISION,
)

from integrated_registry_v1 import ContextRegistry

from integrated_worker_cleanup_v1 import (
    AbortBinding,
    require_idle_binding,
)


class DerivedTuple(tuple):
    pass


class DerivedInt(int):
    pass


class IdleVerificationRegression(unittest.TestCase):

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

    def verify(self):
        require_idle_binding(
            self.registry,
            self.handle,
            self.binding,
        )

    def capture(self):

        snapshot = self.registry.snapshot(
            self.handle
        )

        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            self.assertIsNotNone(entry)

            ticket = entry.ticket

        return snapshot, entry, ticket

    def assert_preserved(self, before):

        snapshot, entry, ticket = before

        self.assertEqual(
            self.registry.snapshot(self.handle),
            snapshot,
        )

        self.assertEqual(
            self.registry.count(), 1
        )

        with self.registry._lock:

            current = self.registry._find(
                self.handle
            )

            self.assertIs(current, entry)
            self.assertIs(current.ticket, ticket)
            self.assertIs(
                current.status, snapshot[1]
            )

    def reject_snapshot(self, value):

        before = self.capture()

        with (
            patch.object(
                self.registry,
                "snapshot",
                return_value=value,
            ) as snapshot,
            patch.object(
                self.registry,
                "owns_idle",
                wraps=self.registry.owns_idle,
            ) as owns,
            patch.object(
                self.registry,
                "cancel",
                wraps=self.registry.cancel,
            ) as cancel,
            patch.object(
                self.registry,
                "worker_returned",
                wraps=self.registry.worker_returned,
            ) as worker,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "IDLE transition binding mismatch",
            ):
                self.verify()

            snapshot.assert_called_once_with(
                self.handle
            )

            owns.assert_not_called()
            cancel.assert_not_called()
            worker.assert_not_called()

        self.assert_preserved(before)

    def reject_field(self, index, value):

        current = list(
            self.registry.snapshot(self.handle)
        )

        current[index] = value

        self.reject_snapshot(tuple(current))

    def reject_binding(self, binding):

        before = self.capture()

        with (
            patch.object(
                self.registry,
                "snapshot",
                wraps=self.registry.snapshot,
            ) as snapshot,
            patch.object(
                self.registry,
                "owns_idle",
                wraps=self.registry.owns_idle,
            ) as owns,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "IDLE transition binding mismatch",
            ):

                require_idle_binding(
                    self.registry,
                    self.handle,
                    binding,
                )

            snapshot.assert_not_called()
            owns.assert_not_called()

        self.assert_preserved(before)

    def reject_ownership(self, value):

        before = self.capture()

        with (
            patch.object(
                self.registry,
                "owns_idle",
                return_value=value,
            ) as owns,
            patch.object(
                self.registry,
                "cancel",
                wraps=self.registry.cancel,
            ) as cancel,
            patch.object(
                self.registry,
                "worker_returned",
                wraps=self.registry.worker_returned,
            ) as worker,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "IDLE transition binding mismatch",
            ):
                self.verify()

            owns.assert_called_once_with(
                self.handle
            )

            cancel.assert_not_called()
            worker.assert_not_called()

        self.assert_preserved(before)

    def test_01_valid_idle(self):

        before = self.capture()
        self.verify()
        self.assert_preserved(before)

    def test_02_missing_snapshot(self):
        self.reject_snapshot(None)

    def test_03_list_snapshot(self):
        self.reject_snapshot(
            list(self.registry.snapshot(self.handle))
        )

    def test_04_short_snapshot(self):
        self.reject_snapshot(
            self.registry.snapshot(self.handle)[:-1]
        )

    def test_05_long_snapshot(self):
        self.reject_snapshot(
            self.registry.snapshot(self.handle)
            + (None,)
        )

    def test_06_tuple_subclass(self):
        self.reject_snapshot(
            DerivedTuple(
                self.registry.snapshot(self.handle)
            )
        )

    def test_07_wrong_protocol_state(self):
        self.reject_field(
            0, ProtocolState.WAIT_M2
        )

    def test_08_string_protocol_state(self):
        self.reject_field(0, "IDLE")

    def test_09_wrong_operation_state(self):
        self.reject_field(
            1, OperationState.READY
        )

    def test_10_string_operation_state(self):
        self.reject_field(1, "IDLE")

    def test_11_boolean_operation(self):
        self.reject_field(2, False)

    def test_12_float_operation(self):
        self.reject_field(2, 0.0)

    def test_13_wrong_operation(self):
        self.reject_field(2, 1)

    def test_14_boolean_revision(self):
        self.reject_field(3, True)

    def test_15_float_revision(self):
        self.reject_field(3, 1.0)

    def test_16_wrong_revision(self):
        self.reject_field(3, 2)

    def test_17_float_deadline(self):
        self.reject_field(
            4, float(self.binding.deadline)
        )

    def test_18_wrong_deadline(self):
        self.reject_field(
            4, self.binding.deadline + 1
        )

    def test_19_integer_subclass(self):

        for index in (2, 3, 4):

            with self.subTest(index=index):

                value = self.registry.snapshot(
                    self.handle
                )[index]

                self.reject_field(
                    index, DerivedInt(value)
                )

    def test_20_invalid_binding_object(self):
        self.reject_binding(object())

    def test_21_boolean_binding_operation(self):
        self.reject_binding(
            replace(self.binding, operation=False)
        )

    def test_22_negative_binding_operation(self):
        self.reject_binding(
            replace(self.binding, operation=-1)
        )

    def test_23_overflow_binding_operation(self):
        self.reject_binding(
            replace(
                self.binding,
                operation=MAX_REVISION + 1,
            )
        )

    def test_24_boolean_binding_revision(self):
        self.reject_binding(
            replace(self.binding, revision=True)
        )

    def test_25_zero_binding_revision(self):
        self.reject_binding(
            replace(self.binding, revision=0)
        )

    def test_26_overflow_binding_revision(self):
        self.reject_binding(
            replace(
                self.binding,
                revision=MAX_REVISION + 1,
            )
        )

    def test_27_float_binding_deadline(self):
        self.reject_binding(
            replace(
                self.binding,
                deadline=float(self.binding.deadline),
            )
        )

    def test_28_zero_binding_deadline(self):
        self.reject_binding(
            replace(self.binding, deadline=0)
        )

    def test_29_overflow_binding_deadline(self):
        self.reject_binding(
            replace(
                self.binding,
                deadline=MAX_REVISION + 1,
            )
        )

    def test_30_string_binding_state(self):
        self.reject_binding(
            replace(self.binding, state="IDLE")
        )

    def test_31_false_ownership(self):
        self.reject_ownership(False)

    def test_32_none_ownership(self):
        self.reject_ownership(None)

    def test_33_integer_ownership(self):
        self.reject_ownership(1)

    def test_34_string_ownership(self):
        self.reject_ownership("OK")

    def test_35_ownership_exception(self):

        before = self.capture()

        with patch.object(
            self.registry,
            "owns_idle",
            side_effect=RuntimeError(
                "Injected ownership failure"
            ),
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Injected ownership failure",
            ):
                self.verify()

        self.assert_preserved(before)

    def test_36_hidden_ticket(self):

        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            entry.ticket = object()

        before = self.capture()

        with self.assertRaisesRegex(
            RuntimeError,
            "IDLE transition binding mismatch",
        ):
            self.verify()

        self.assert_preserved(before)

    def test_37_hidden_false_ticket(self):

        with self.registry._lock:

            entry = self.registry._find(
                self.handle
            )

            entry.ticket = False

        before = self.capture()

        with self.assertRaisesRegex(
            RuntimeError,
            "IDLE transition binding mismatch",
        ):
            self.verify()

        self.assert_preserved(before)

    def test_38_forged_handle(self):

        before = self.capture()

        forged = replace(self.handle)

        self.assertIsNot(
            forged, self.handle
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "IDLE transition binding mismatch",
        ):

            require_idle_binding(
                self.registry,
                forged,
                self.binding,
            )

        self.assert_preserved(before)

    def test_39_real_discard_transition(self):

        ticket = self.registry.issue(
            self.handle, 101, 1
        )

        self.assertIsNotNone(ticket)

        self.assertIs(
            self.registry.complete(
                self.handle, ticket, 102, 1
            ),
            True,
        )

        self.assertIs(
            self.registry.discard_ready(
                self.handle, ticket
            ),
            True,
        )

        self.binding = replace(
            self.binding, operation=1
        )

        before = self.capture()

        self.verify()

        self.assert_preserved(before)

        self.assertIsNone(before[2])

    def test_40_real_advance_transition(self):

        ticket = self.registry.issue(
            self.handle, 101, 1
        )

        self.assertIsNotNone(ticket)

        self.assertIs(
            self.registry.complete(
                self.handle, ticket, 102, 1
            ),
            True,
        )

        self.assertIs(
            self.registry.advance(
                self.handle, ticket, 103, 1
            ),
            True,
        )

        self.binding = replace(
            self.binding,
            state=ProtocolState.WAIT_M2,
            operation=1,
        )

        before = self.capture()

        self.verify()

        self.assert_preserved(before)

        self.assertIsNone(before[2])


if __name__ == "__main__":
    unittest.main(verbosity=2)
