"""Independent M2 caller binding adversarial tests."""

import unittest

from contextlib import ExitStack
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from test_integrated_m2_adversarial_v1 import (
    M2AdversarialRegression,
)
from integrated_worker_cleanup_v1 import AbortBinding


class M2BindingRegression:

    setUp = M2AdversarialRegression.setUp
    stage = M2AdversarialRegression.stage
    receive = M2AdversarialRegression.receive
    assert_aborted = M2AdversarialRegression.assert_aborted

    def prepare_context(self):
        handle, original, frame = self.stage()

        self.handle = handle
        self.original = original
        self.frame = frame

        self.key = handle.context.replay_key
        self.registry = self.coordinator._registry

        self.binding = (
            self.coordinator._abort_bindings[self.key]
        )

        self.assertIs(
            self.binding.state,
            ProtocolState.WAIT_M2,
        )

        self.assertEqual(
            self.binding.operation, 1
        )

    def corrupt(self, field, value):
        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIsNotNone(entry)

            setattr(entry, field, value)

    def assert_no_installation(self):
        with self.store.writer() as db:
            for table in ("intent", "session"):
                count = db.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]

                self.assertEqual(count, 0)

    def assert_fail_closed(self, destroyed=False):
        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(
                self.handle.context
            ),
            "RESERVED",
        )

        self.assertIn(
            self.key,
            self.coordinator._abort_bindings,
        )

        self.assertNotIn(
            self.key,
            self.coordinator._m3_candidates,
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
        )

        if destroyed:
            self.assertNotIn(
                self.key,
                self.coordinator._candidates,
            )

            self.assertEqual(
                self.adapter.destroy_attempts, 1
            )

            self.assertEqual(
                self.adapter.destroyed, 1
            )

            self.assertEqual(
                len(self.adapter.live), 0
            )

        else:
            self.assertIs(
                self.coordinator._candidates[self.key],
                self.original,
            )

            self.assertEqual(
                self.adapter.destroy_attempts, 0
            )

            self.assertEqual(
                self.adapter.destroyed, 0
            )

            self.assertEqual(
                len(self.adapter.live), 1
            )

            self.assertIs(
                self.adapter.live[0],
                self.original.ephemeral_handle,
            )

        self.assert_no_installation()

        self.assertTrue(self.store.integrity())

        self.assertEqual(
            self.coordinator.start(self.peer),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            self.receive(self.handle, self.frame),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(self.handle),
            "COORDINATOR_BLOCKED",
        )

    def assert_rejected(
        self,
        action,
        message,
        destroyed=False,
    ):
        with ExitStack() as stack:
            mocks = []

            for owner, name in (
                (self.registry, "cancel"),
                (self.registry, "worker_returned"),
                (self.registry, "retire_aborted"),
                (self.store, "abort_reservation"),
            ):
                mock = stack.enter_context(
                    patch.object(
                        owner,
                        name,
                        wraps=getattr(owner, name),
                    )
                )

                mocks.append(mock)

            with self.assertRaisesRegex(
                RuntimeError, message
            ):
                action()

            for mock in mocks:
                mock.assert_not_called()

        self.assert_fail_closed(destroyed)

    def receive_current(self):
        return self.receive(
            self.handle,
            self.frame,
        )

    def test_01_initial_operation_corruption(self):
        self.prepare_context()

        self.corrupt(
            "operation",
            self.binding.operation + 1,
        )

        self.assert_rejected(
            self.receive_current,
            "M2 caller binding mismatch",
        )

        self.assertEqual(
            self.adapter.decap_calls, 0
        )

    def test_02_initial_revision_corruption(self):
        self.prepare_context()

        self.corrupt(
            "revision",
            self.binding.revision + 1,
        )

        self.assert_rejected(
            self.receive_current,
            "M2 caller binding mismatch",
        )

    def test_03_initial_deadline_corruption(self):
        self.prepare_context()

        self.corrupt(
            "deadline_ms",
            self.binding.deadline + 1,
        )

        self.assert_rejected(
            self.receive_current,
            "M2 caller binding mismatch",
        )

    def test_04_issue_operation_corruption(self):
        self.prepare_context()

        issue = self.registry.issue

        def corrupt_issue(*args):
            self.corrupt("operation", 2)

            return issue(*args)

        with patch.object(
            self.registry,
            "issue",
            side_effect=corrupt_issue,
        ):
            self.assert_rejected(
                self.receive_current,
                "Caller cancellation binding mismatch",
            )

        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIs(
                entry.status,
                OperationState.RUNNING,
            )

            self.assertIsNotNone(entry.ticket)

            self.assertEqual(entry.operation, 3)

        binding = self.coordinator._abort_bindings[
            self.key
        ]

        self.assertIs(binding, self.binding)
        self.assertIs(type(binding), AbortBinding)

        self.assertIs(
            binding.state,
            ProtocolState.WAIT_M2,
        )

        self.assertEqual(binding.operation, 1)

        self.assertEqual(
            binding.revision,
            self.binding.revision,
        )

        self.assertEqual(
            binding.deadline,
            self.binding.deadline,
        )

        self.assertEqual(
            self.adapter.decap_calls, 0
        )

    def test_05_decapsulation_corruption(self):
        self.prepare_context()

        def corrupt_decap(*args):
            self.corrupt(
                "deadline_ms",
                self.binding.deadline + 1,
            )

            raise RuntimeError(
                "Injected decapsulation failure"
            )

        with patch.object(
            self.adapter,
            "decapsulate",
            side_effect=corrupt_decap,
        ):
            self.assert_rejected(
                self.receive_current,
                "Caller cancellation binding mismatch",
            )

    def test_06_pre_destruction_corruption(self):
        self.prepare_context()

        complete = self.registry.complete

        def corrupt_complete(*args):
            result = complete(*args)

            self.assertIs(result, True)

            self.corrupt(
                "deadline_ms",
                self.binding.deadline + 1,
            )

            return result

        with patch.object(
            self.registry,
            "complete",
            side_effect=corrupt_complete,
        ):
            self.assert_rejected(
                self.receive_current,
                "Caller cancellation binding mismatch",
            )

        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIs(
                entry.status,
                OperationState.READY,
            )

            self.assertIsNotNone(entry.ticket)

    def test_07_transition_corruption(self):
        self.prepare_context()

        advance = self.registry.advance
        binding_before = []

        def corrupt_advance(*args):

            previous = self.coordinator._abort_bindings[
                self.key
            ]

            self.assertIs(type(previous), AbortBinding)
            self.assertIs(
                previous.state, ProtocolState.WAIT_M2
            )
            self.assertEqual(previous.operation, 2)

            binding_before.append(previous)

            result = advance(*args)

            self.assertIs(result, True)

            self.corrupt(
                "state",
                ProtocolState.WAIT_M2,
            )

            return result

        with patch.object(
            self.registry,
            "advance",
            side_effect=corrupt_advance,
        ):
            self.assert_rejected(
                self.receive_current,
                "Caller cancellation binding mismatch",
                destroyed=True,
            )

        self.assertEqual(len(binding_before), 1)

        binding = self.coordinator._abort_bindings[
            self.key
        ]

        self.assertIs(binding, binding_before[0])

        self.assertIs(
            binding.state, ProtocolState.WAIT_M2
        )

        self.assertEqual(binding.operation, 2)

        self.assertEqual(
            binding.revision, self.binding.revision
        )

        self.assertEqual(
            binding.deadline, self.binding.deadline
        )

    def test_08_staged_cancellation_corruption(self):
        self.prepare_context()

        self.corrupt(
            "deadline_ms",
            self.binding.deadline + 1,
        )

        self.assert_rejected(
            lambda: self.coordinator.cancel_staged(
                self.handle
            ),
            "Staged caller binding mismatch",
        )

    def test_09_successful_abort_metadata_retirement(self):
        self.prepare_context()

        self.adapter.fail_decap = True

        with self.assertRaisesRegex(
            RuntimeError,
            "Injected decapsulation failure",
        ):
            self.receive_current()

        self.assert_aborted(self.handle)

        self.assertNotIn(
            self.key,
            self.coordinator._abort_bindings,
        )

    def test_10_wait_m4_metadata_retirement(self):
        self.prepare_context()

        self.assertEqual(
            self.receive_current(),
            "M3_STAGED",
        )

        binding = (
            self.coordinator._abort_bindings[self.key]
        )

        self.assertIs(
            binding.state,
            ProtocolState.WAIT_M4,
        )

        self.assertEqual(binding.operation, 2)

        self.assertEqual(
            binding.revision,
            self.binding.revision,
        )

        self.assertEqual(
            binding.deadline,
            self.binding.deadline,
        )

        self.assertEqual(
            self.coordinator.cancel_staged(self.handle),
            "ABORTED",
        )

        self.assertNotIn(
            self.key,
            self.coordinator._abort_bindings,
        )

        self.assertEqual(
            self.coordinator.registry_count(), 0
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assert_no_installation()

        self.assertTrue(self.store.integrity())


    def test_11_issue_mutation_then_exception(self):
        self.prepare_context()

        issue = self.registry.issue

        def issue_then_fail(*args):
            ticket = issue(*args)

            self.assertIsNotNone(ticket)

            raise RuntimeError(
                "Injected post-issue failure"
            )

        with patch.object(
            self.registry,
            "issue",
            side_effect=issue_then_fail,
        ):
            self.assert_rejected(
                self.receive_current,
                "Caller cancellation binding mismatch",
            )

        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIs(
                entry.status,
                OperationState.RUNNING,
            )

            self.assertEqual(entry.operation, 2)
            self.assertIsNotNone(entry.ticket)

        self.assertIs(
            self.coordinator._abort_bindings[self.key],
            self.binding,
        )

        self.assertEqual(
            self.adapter.decap_calls, 0
        )

    def test_12_advance_mutation_then_exception(self):
        self.prepare_context()

        advance = self.registry.advance

        def advance_then_fail(*args):
            result = advance(*args)

            self.assertIs(result, True)

            raise RuntimeError(
                "Injected post-advance failure"
            )

        with patch.object(
            self.registry,
            "advance",
            side_effect=advance_then_fail,
        ):
            self.assert_rejected(
                self.receive_current,
                "Caller cancellation binding mismatch",
                destroyed=True,
            )

        with self.registry._lock:
            entry = self.registry._find(self.handle)

            self.assertIs(
                entry.state,
                ProtocolState.WAIT_M4,
            )

            self.assertIs(
                entry.status,
                OperationState.IDLE,
            )

            self.assertIsNone(entry.ticket)

        binding = (
            self.coordinator._abort_bindings[self.key]
        )

        self.assertIs(
            binding.state,
            ProtocolState.WAIT_M2,
        )

        self.assertEqual(binding.operation, 2)

    def exercise_retries(self, count):
        with patch(
            "integrated_initiator_v1.build_m3",
            return_value=("INVALID_MACR", None),
        ) as builder:

            for attempt in range(1, count + 1):
                self.assertEqual(
                    self.receive_current(),
                    "INVALID_MACR",
                )

                binding = (
                    self.coordinator._abort_bindings[
                        self.key
                    ]
                )

                self.assertIs(
                    binding.state,
                    ProtocolState.WAIT_M2,
                )

                self.assertEqual(
                    binding.operation,
                    1 + attempt,
                )

                self.assertEqual(
                    binding.revision,
                    self.binding.revision,
                )

                self.assertEqual(
                    binding.deadline,
                    self.binding.deadline,
                )

                self.assertEqual(
                    self.registry.snapshot(self.handle),
                    (
                        ProtocolState.WAIT_M2,
                        OperationState.IDLE,
                        1 + attempt,
                        self.binding.revision,
                        self.binding.deadline,
                    ),
                )

                with self.registry._lock:
                    entry = self.registry._find(
                        self.handle
                    )

                    self.assertIsNone(entry.ticket)

                self.assertIs(
                    self.coordinator._candidates[self.key],
                    self.original,
                )

                self.assertEqual(
                    self.adapter.destroy_attempts, 0
                )

                self.assertFalse(
                    self.coordinator.blocked()
                )

                self.assertEqual(
                    self.store.pending_count(), 1
                )

                self.assert_no_installation()

            self.assertEqual(
                builder.call_count, count
            )

    def test_13_retry_binding_lifecycle(self):
        self.prepare_context()

        self.exercise_retries(5)

        self.assertEqual(
            self.receive_current(),
            "M3_STAGED",
        )

        binding = (
            self.coordinator._abort_bindings[self.key]
        )

        self.assertIs(
            binding.state,
            ProtocolState.WAIT_M4,
        )

        self.assertEqual(binding.operation, 7)

        self.assertEqual(
            binding.deadline,
            self.binding.deadline,
        )

        self.assertEqual(
            binding.revision,
            self.binding.revision,
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(
            self.coordinator.cancel_staged(self.handle),
            "ABORTED",
        )

        self.assertNotIn(
            self.key,
            self.coordinator._abort_bindings,
        )

        self.assertEqual(
            self.coordinator.registry_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assert_no_installation()
        self.assertTrue(self.store.integrity())

    def test_14_retry_then_cancel(self):
        self.prepare_context()

        self.exercise_retries(5)

        self.assertEqual(
            self.coordinator.cancel_staged(self.handle),
            "ABORTED",
        )

        self.assert_aborted(self.handle)

        self.assertNotIn(
            self.key,
            self.coordinator._abort_bindings,
        )

        self.assert_no_installation()


class TestM2BindingDelete(
    M2BindingRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM2BindingWal(
    M2BindingRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
