"""Independent responder M3/M4 cancellation binding tests.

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

from test_integrated_receive_m3_v1 import (
    ReceiveM3Regression,
    mutate,
)

from test_integrated_responder_binding_adversarial_v1 import (
    ResponderBindingRegression,
)


class M3BindingRegression:

    setUp = ReceiveM3Regression.setUp
    stage = ReceiveM3Regression.stage
    assert_wait_m3 = ReceiveM3Regression.assert_wait_m3
    assert_ready = ReceiveM3Regression.assert_ready
    assert_aborted = ReceiveM3Regression.assert_aborted

    assert_no_installation = (
        ResponderBindingRegression.assert_no_installation
    )

    def binding(self, operation):

        return AbortBinding(
            state=ProtocolState.WAIT_M3,
            operation=operation,
            revision=1,
            deadline=self.now + HANDSHAKE_TIMEOUT_MS,
        )

    def assert_binding(self, handle, operation, status):

        coordinator = self.coordinator
        registry = coordinator._registry
        key = handle.context.replay_key

        binding = coordinator._abort_bindings[key]

        self.assertIs(type(binding), AbortBinding)

        self.assertEqual(
            binding,
            self.binding(operation),
        )

        self.assertEqual(
            coordinator.snapshot(handle),
            (
                ProtocolState.WAIT_M3,
                status,
                operation,
                binding.revision,
                binding.deadline,
            ),
        )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)

            if status in (
                OperationState.IDLE,
                OperationState.ABORT_PENDING,
            ):
                self.assertIsNone(entry.ticket)

            elif status is OperationState.READY:

                ticket, _ = (
                    coordinator._m4_candidates[key]
                )

                self.assertIs(entry.ticket, ticket)

        return binding

    def assert_blocked(self, handle):

        coordinator = self.coordinator

        self.assertTrue(coordinator.blocked())

        self.assertEqual(
            coordinator.registry_count(), 1
        )

        self.assertEqual(
            coordinator.receive_m1(b""),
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

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assert_no_installation()

        self.assertTrue(self.store.integrity())

    def check_fault(
        self,
        phase,
        field=None,
        value=None,
    ):

        handle, original, third = self.stage()

        coordinator = self.coordinator
        registry = coordinator._registry
        key = handle.context.replay_key

        initial_binding = self.assert_binding(
            handle, 1, OperationState.IDLE
        )

        original_issue = registry.issue
        original_complete = registry.complete
        original_discard = registry.discard_ready

        captured = []

        def capture(forge=False):

            with registry._lock:

                entry = registry._find(handle)

                self.assertIsNotNone(entry)

                if field is not None:
                    setattr(entry, field, value)

                if forge:

                    self.assertIsNotNone(entry.ticket)

                    forged = replace(entry.ticket)

                    self.assertIsNot(
                        forged, entry.ticket
                    )

                    entry.ticket = forged

                captured.append((
                    entry.ticket,
                    entry.state,
                    entry.status,
                    entry.operation,
                    entry.revision,
                    entry.deadline_ms,
                ))

        def issue_fault(*args):

            ticket = original_issue(*args)

            self.assertIsNotNone(ticket)

            capture()

            return ticket

        def builder_fault(*args):

            capture()

            raise RuntimeError(
                "Injected builder failure"
            )

        def complete_fault(*args):

            result = original_complete(*args)

            self.assertIs(result, True)

            capture(forge=(phase == "forged_ready"))

            return result

        def issue_then_fail(*args):

            ticket = original_issue(*args)

            self.assertIsNotNone(ticket)

            capture()

            raise RuntimeError(
                "Injected post-issue failure"
            )

        def discard_fault(*args):

            result = original_discard(*args)

            self.assertIs(result, True)

            capture()

            return result

        with ExitStack() as stack:

            if phase == "initial":

                capture()

            elif phase == "issue":

                stack.enter_context(
                    patch.object(
                        registry,
                        "issue",
                        side_effect=issue_fault,
                    )
                )

            elif phase == "builder":

                stack.enter_context(
                    patch(
                        "integrated_responder_v1.build_m4",
                        side_effect=builder_fault,
                    )
                )

            elif phase in (
                "complete",
                "forged_ready",
            ):

                stack.enter_context(
                    patch.object(
                        registry,
                        "complete",
                        side_effect=complete_fault,
                    )
                )

            elif phase == "issue_exception":

                stack.enter_context(
                    patch.object(
                        registry,
                        "issue",
                        side_effect=issue_then_fail,
                    )
                )

            elif phase == "discard":

                stack.enter_context(
                    patch.object(
                        registry,
                        "discard_ready",
                        side_effect=discard_fault,
                    )
                )

            else:
                self.fail("Unknown fault phase")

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

            errors = {
                "initial":
                    "M3 caller binding mismatch",

                "forged_ready":
                    "Cancellation READY ownership mismatch",
            }

            expected_error = errors.get(
                phase,
                "Caller cancellation binding mismatch",
            )

            frame = (
                mutate(third.frame, 44)
                if phase == "discard"
                else third.frame
            )

            with self.assertRaisesRegex(
                RuntimeError,
                expected_error,
            ):
                coordinator.receive_m3(
                    handle, frame
                )

            cancel.assert_not_called()
            worker.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        self.assertEqual(len(captured), 1)

        (
            ticket,
            state,
            status,
            operation,
            revision,
            deadline,
        ) = captured[0]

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

        expected_operation = (
            1
            if phase in (
                "initial",
                "issue",
                "issue_exception",
            )
            else 2
        )

        binding = coordinator._abort_bindings[key]

        self.assertIs(type(binding), AbortBinding)

        self.assertEqual(
            binding,
            self.binding(expected_operation),
        )

        if expected_operation == 1:

            self.assertIs(
                binding,
                initial_binding,
            )

        self.assertIs(
            coordinator._candidates[key],
            original,
        )

        self.assertNotIn(
            key,
            coordinator._m4_candidates,
        )

        self.assertEqual(
            coordinator.staged_count(), 1
        )

        self.assertEqual(
            coordinator.m4_staged_count(), 0
        )

        self.assert_blocked(handle)

    def test_01_initial_operation_corruption(self):

        self.check_fault(
            "initial",
            "operation",
            2,
        )

    def test_02_initial_revision_corruption(self):

        self.check_fault(
            "initial",
            "revision",
            2,
        )

    def test_03_initial_deadline_corruption(self):

        self.check_fault(
            "initial",
            "deadline_ms",
            self.now + HANDSHAKE_TIMEOUT_MS + 1,
        )

    def test_04_worker_issuance_corruption(self):

        self.check_fault(
            "issue",
            "operation",
            3,
        )

    def test_05_builder_mutation_then_exception(self):

        self.check_fault(
            "builder",
            "deadline_ms",
            self.now + HANDSHAKE_TIMEOUT_MS + 1,
        )

    def test_06_ready_metadata_corruption(self):

        self.check_fault(
            "complete",
            "revision",
            2,
        )

    def test_07_forged_ready_ticket(self):

        self.check_fault("forged_ready")

    def test_08_issue_mutation_then_exception(self):

        self.check_fault("issue_exception")

    def test_09_retry_transition_corruption(self):

        self.check_fault(
            "discard",
            "operation",
            3,
        )

    def check_staged_corruption(self, ready):

        handle, original, third = self.stage()

        coordinator = self.coordinator
        registry = coordinator._registry
        key = handle.context.replay_key

        if ready:

            self.assertEqual(
                coordinator.receive_m3(
                    handle, third.frame
                ),
                "M4_STAGED",
            )

            self.assert_ready(
                handle, original, third
            )

            staged = coordinator._m4_candidates[key]

            binding = self.assert_binding(
                handle, 2, OperationState.READY
            )

        else:

            binding = self.assert_binding(
                handle, 1, OperationState.IDLE
            )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)

            entry.deadline_ms += 1

            retained_ticket = entry.ticket

        corrupted = registry.snapshot(handle)

        with patch.object(
            registry,
            "cancel",
            wraps=registry.cancel,
        ) as cancel, patch.object(
            registry,
            "worker_returned",
            wraps=registry.worker_returned,
        ) as worker, patch.object(
            self.store,
            "abort_reservation",
            wraps=self.store.abort_reservation,
        ) as abort, patch.object(
            registry,
            "retire_aborted",
            wraps=registry.retire_aborted,
        ) as retire:

            with self.assertRaisesRegex(
                RuntimeError,
                "Responder staged caller binding mismatch",
            ):
                coordinator.cancel_staged(handle)

            cancel.assert_not_called()
            worker.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        self.assertEqual(
            registry.snapshot(handle),
            corrupted,
        )

        self.assertIs(
            coordinator._abort_bindings[key],
            binding,
        )

        with registry._lock:

            self.assertIs(
                registry._find(handle).ticket,
                retained_ticket,
            )

        if ready:

            self.assertIs(
                coordinator._m4_candidates[key],
                staged,
            )

            self.assertNotIn(
                key, coordinator._candidates
            )

        else:

            self.assertIs(
                coordinator._candidates[key],
                original,
            )

            self.assertNotIn(
                key, coordinator._m4_candidates
            )

        self.assertEqual(
            coordinator.staged_count(), 1
        )

        self.assert_blocked(handle)

    def test_10_staged_m2_binding_corruption(self):

        self.check_staged_corruption(False)

    def test_11_staged_m4_binding_corruption(self):

        self.check_staged_corruption(True)

    def test_12_repeated_invalid_maci_lifecycle(self):

        handle, original, third = self.stage()

        coordinator = self.coordinator
        key = handle.context.replay_key

        self.assert_binding(
            handle, 1, OperationState.IDLE
        )

        for attempt in range(1, 11):

            self.assertEqual(
                coordinator.receive_m3(
                    handle,
                    mutate(third.frame, 44),
                ),
                "INVALID_MACI",
            )

            self.assert_wait_m3(
                handle, original
            )

            self.assert_binding(
                handle,
                1 + attempt,
                OperationState.IDLE,
            )

            self.assert_no_installation()

        self.assertEqual(
            coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        self.assert_binding(
            handle, 12, OperationState.READY
        )

        self.assert_ready(
            handle, original, third
        )

        self.assertEqual(
            coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assertNotIn(
            key, coordinator._abort_bindings
        )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_13_successful_m4_binding_lifecycle(self):

        handle, original, third = self.stage()

        coordinator = self.coordinator
        registry = coordinator._registry
        key = handle.context.replay_key

        initial = self.assert_binding(
            handle, 1, OperationState.IDLE
        )

        self.assertEqual(
            coordinator.receive_m3(handle, b""),
            "INVALID_FRAME",
        )

        self.assertIs(
            coordinator._abort_bindings[key],
            initial,
        )

        self.assertEqual(
            coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        binding = self.assert_binding(
            handle, 2, OperationState.READY
        )

        self.assert_ready(
            handle, original, third
        )

        durable_abort = self.store.abort_reservation

        def checked_abort(*args, **kwargs):

            self.assertNotIn(
                key, coordinator._candidates
            )

            self.assertNotIn(
                key, coordinator._m4_candidates
            )

            self.assertIs(
                coordinator._abort_bindings[key],
                binding,
            )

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

            return durable_abort(*args, **kwargs)

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=checked_abort,
        ) as abort:

            self.assertEqual(
                coordinator.cancel_staged(handle),
                "ABORTED",
            )

            abort.assert_called_once_with(
                handle.context,
                binding.revision,
            )

        self.assertNotIn(
            key, coordinator._abort_bindings
        )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_14_failed_abort_metadata_retention(self):

        handle, original, third = self.stage()

        coordinator = self.coordinator
        registry = coordinator._registry
        key = handle.context.replay_key

        self.assertEqual(
            coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        binding = self.assert_binding(
            handle, 2, OperationState.READY
        )

        self.assert_ready(
            handle, original, third
        )

        with patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED",
        ) as abort, patch.object(
            registry,
            "retire_aborted",
            wraps=registry.retire_aborted,
        ) as retire:

            with self.assertRaisesRegex(
                RuntimeError,
                "Durable abort unresolved",
            ):
                coordinator.cancel_staged(handle)

            abort.assert_called_once_with(
                handle.context,
                binding.revision,
            )

            retire.assert_not_called()

        self.assertIs(
            coordinator._abort_bindings[key],
            binding,
        )

        self.assert_binding(
            handle,
            2,
            OperationState.ABORT_PENDING,
        )

        self.assertEqual(
            coordinator.staged_count(), 0
        )

        self.assertEqual(
            coordinator.m4_staged_count(), 0
        )

        self.assert_blocked(handle)


class TestM3BindingDelete(
    M3BindingRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM3BindingWal(
    M3BindingRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
