"""Independent responder M1 cancellation binding tests.

Synthetic fault injection.
No production cryptographic certification.
"""

import unittest

from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
    HANDSHAKE_TIMEOUT_MS,
)

from integrated_worker_cleanup_v1 import AbortBinding

from test_integrated_responder_adversarial_v1 import (
    ResponderAdversarial,
)


class ResponderBindingRegression:

    setUp = ResponderAdversarial.setUp
    frame = ResponderAdversarial.frame
    context = ResponderAdversarial.context
    new_coordinator = ResponderAdversarial.new_coordinator
    assert_empty = ResponderAdversarial.assert_empty

    def assert_no_installation(self):

        db = self.store.connect()

        try:
            for table in (
                "intent",
                "session",
                "wrapped_keys",
                "outgoing",
                "incoming",
                "completion",
            ):
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM " + table
                    ).fetchone()[0],
                    0,
                )
        finally:
            db.close()

    def check_fault(self, phase, field=None, value=None):

        coordinator = self.coordinator
        registry = coordinator._registry

        captured = []
        binding_before_advance = []

        original_register = registry.register
        original_issue = registry.issue
        original_complete = registry.complete
        original_advance = registry.advance
        original_encap = self.adapter.encapsulate

        def capture(handle):

            with registry._lock:
                entry = registry._find(handle)

                self.assertIsNotNone(entry)

                if field is not None:
                    setattr(entry, field, value)

                captured.append((
                    handle,
                    entry.ticket,
                    entry.state,
                    entry.status,
                    entry.operation,
                    entry.revision,
                    entry.deadline_ms,
                ))

        def register_fault(*args):

            status, handle = original_register(*args)

            self.assertEqual(status, "REGISTERED")

            capture(handle)

            return status, handle

        def completion_fault(handle, ticket, *args):

            capture(handle)

            raise RuntimeError(
                "Injected completion failure"
            )

        def encap_fault(*args):

            result = original_encap(*args)

            with registry._lock:
                entries = list(
                    registry._entries.values()
                )

                self.assertEqual(len(entries), 1)

                handle = entries[0].handle

            capture(handle)

            raise RuntimeError(
                "Injected encapsulation failure"
            )

        def ready_fault(handle, ticket, *args):

            result = original_complete(
                handle, ticket, *args
            )

            self.assertIs(result, True)

            with registry._lock:
                entry = registry._find(handle)

                forged = replace(ticket)

                self.assertIsNot(forged, ticket)

                entry.ticket = forged

            capture(handle)

            return result

        def advance_fault(handle, ticket, *args):

            key = handle.context.replay_key

            previous = coordinator._abort_bindings[key]

            self.assertIs(type(previous), AbortBinding)

            self.assertIs(
                previous.state, ProtocolState.PRE_M2
            )

            self.assertEqual(previous.operation, 1)

            binding_before_advance.append(previous)

            result = original_advance(
                handle, ticket, *args
            )

            self.assertIs(result, True)

            capture(handle)

            return result

        def issue_then_fail(handle, *args):

            ticket = original_issue(handle, *args)

            self.assertIsNotNone(ticket)

            capture(handle)

            raise RuntimeError(
                "Injected post-issue failure"
            )

        def advance_then_fail(handle, ticket, *args):

            result = original_advance(
                handle, ticket, *args
            )

            self.assertIs(result, True)

            capture(handle)

            raise RuntimeError(
                "Injected post-advance failure"
            )

        faults = {
            "register": (
                registry, "register", register_fault
            ),
            "complete": (
                registry, "complete", completion_fault
            ),
            "encap": (
                self.adapter, "encapsulate", encap_fault
            ),
            "ready": (
                registry, "complete", ready_fault
            ),
            "advance": (
                registry, "advance", advance_fault
            ),
            "issue_exception": (
                registry, "issue", issue_then_fail
            ),
            "advance_exception": (
                registry, "advance", advance_then_fail
            ),
        }

        target, method, effect = faults[phase]

        frame = self.frame(1)

        with ExitStack() as stack:

            stack.enter_context(
                patch.object(
                    target,
                    method,
                    side_effect=effect,
                )
            )

            cancel = stack.enter_context(
                patch.object(
                    registry,
                    "cancel",
                    wraps=registry.cancel,
                )
            )

            worker = stack.enter_context(
                patch.object(
                    registry,
                    "worker_returned",
                    wraps=registry.worker_returned,
                )
            )

            abort = stack.enter_context(
                patch.object(
                    self.store,
                    "abort_reservation",
                    wraps=self.store.abort_reservation,
                )
            )

            retire = stack.enter_context(
                patch.object(
                    registry,
                    "retire_aborted",
                    wraps=registry.retire_aborted,
                )
            )

            unreserved = stack.enter_context(
                patch.object(
                    registry,
                    "_retire_unreserved",
                    wraps=registry._retire_unreserved,
                )
            )

            expected_error = (
                "Cancellation READY ownership mismatch"
                if phase == "ready"
                else "Caller cancellation binding mismatch"
            )

            with self.assertRaisesRegex(
                RuntimeError,
                expected_error,
            ):
                coordinator.receive_m1(frame)

            cancel.assert_not_called()
            worker.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()
            unreserved.assert_not_called()

        self.assertEqual(len(captured), 1)

        (
            handle,
            ticket,
            state,
            status,
            operation,
            revision,
            deadline,
        ) = captured[0]

        key = handle.context.replay_key

        if phase == "ready":

            # A forged registry READY ticket must not
            # authorize durable abort.
            #
            # This assertion deliberately checks the
            # existing helper for an ownership gap.

            abort.assert_not_called()
            retire.assert_not_called()

        self.assertTrue(coordinator.blocked())

        self.assertEqual(
            coordinator.registry_count(), 1
        )

        self.assertEqual(
            coordinator.staged_count(), 0
        )

        self.assertEqual(
            coordinator.m4_staged_count(), 0
        )

        self.assertIn(
            key, coordinator._abort_bindings
        )

        binding = coordinator._abort_bindings[key]

        self.assertIs(type(binding), AbortBinding)

        self.assertEqual(binding.revision, 1)

        self.assertEqual(
            binding.deadline,
            self.now + HANDSHAKE_TIMEOUT_MS,
        )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)

            self.assertIs(entry.ticket, ticket)
            self.assertIs(entry.state, state)
            self.assertIs(entry.status, status)

            self.assertEqual(
                entry.operation, operation
            )

            self.assertEqual(
                entry.revision, revision
            )

            self.assertEqual(
                entry.deadline_ms, deadline
            )

        if phase == "register":

            self.assertEqual(
                self.store.pending_count(), 0
            )

            self.assertIsNone(
                self.store.replay_state(handle.context)
            )

            self.assertEqual(
                self.adapter.encap_calls, 0
            )

            self.assertEqual(binding.operation, 0)

        else:

            self.assertEqual(
                self.store.pending_count(), 1
            )

            self.assertEqual(
                self.store.replay_state(handle.context),
                "RESERVED",
            )

            expected_operation = (
                0 if phase == "issue_exception" else 1
            )

            self.assertEqual(
                binding.operation,
                expected_operation,
            )

        self.assertIs(
            binding.state, ProtocolState.PRE_M2
        )

        if phase == "advance":

            self.assertEqual(
                len(binding_before_advance), 1
            )

            self.assertIs(
                binding, binding_before_advance[0]
            )

        else:
            self.assertEqual(
                binding_before_advance, []
            )

        self.assertEqual(
            coordinator.receive_m1(self.frame(2)),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            coordinator.receive_m3(handle, b""),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )

        self.assert_no_installation()
        self.assertTrue(self.store.integrity())

    def test_01_registration_deadline_corruption(self):

        self.check_fault(
            "register",
            "deadline_ms",
            self.now + HANDSHAKE_TIMEOUT_MS + 1,
        )

    def test_02_pre_m2_state_corruption(self):

        self.check_fault(
            "complete",
            "state",
            ProtocolState.WAIT_M3,
        )

    def test_03_worker_operation_corruption(self):

        self.check_fault(
            "complete",
            "operation",
            2,
        )

    def test_04_revision_corruption(self):

        self.check_fault(
            "complete",
            "revision",
            2,
        )

    def test_05_deadline_corruption(self):

        self.check_fault(
            "complete",
            "deadline_ms",
            self.now + HANDSHAKE_TIMEOUT_MS + 1,
        )

    def test_06_encapsulation_corruption(self):

        self.check_fault(
            "encap",
            "operation",
            2,
        )

    def test_07_ready_ticket_identity_corruption(self):

        self.check_fault("ready")

    def test_08_advance_transition_corruption(self):

        self.check_fault(
            "advance",
            "state",
            ProtocolState.PRE_M2,
        )

    def test_09_issue_mutation_then_exception(self):

        self.check_fault("issue_exception")

    def test_10_advance_mutation_then_exception(self):

        self.check_fault("advance_exception")

    def test_11_successful_binding_lifecycle(self):

        status, handle = self.coordinator.receive_m1(
            self.frame(1)
        )

        self.assertEqual(status, "M2_STAGED")

        key = handle.context.replay_key

        binding = self.coordinator._abort_bindings[key]

        self.assertIs(type(binding), AbortBinding)

        self.assertEqual(
            binding,
            AbortBinding(
                state=ProtocolState.WAIT_M3,
                operation=1,
                revision=1,
                deadline=self.now + HANDSHAKE_TIMEOUT_MS,
            ),
        )

        self.assertEqual(
            self.coordinator.snapshot(handle),
            (
                ProtocolState.WAIT_M3,
                OperationState.IDLE,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assertNotIn(
            key, self.coordinator._abort_bindings
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assert_empty()
        self.assert_no_installation()

    def test_12_failed_abort_metadata_retention(self):

        status, handle = self.coordinator.receive_m1(
            self.frame(1)
        )

        self.assertEqual(status, "M2_STAGED")

        key = handle.context.replay_key

        binding = self.coordinator._abort_bindings[key]

        with patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED",
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Durable abort unresolved",
            ):
                self.coordinator.cancel_staged(handle)

        self.assertTrue(self.coordinator.blocked())

        self.assertIs(
            self.coordinator._abort_bindings[key],
            binding,
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertIs(
            self.coordinator.snapshot(handle)[1],
            OperationState.ABORT_PENDING,
        )

        self.assert_no_installation()
        self.assertTrue(self.store.integrity())


class TestResponderBindingDelete(
    ResponderBindingRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestResponderBindingWal(
    ResponderBindingRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
