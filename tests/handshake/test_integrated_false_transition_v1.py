"""False-success transition regression."""

import unittest
from unittest.mock import patch

import test_integrated_transition_ownership_v1 as advance_fixtures
import test_integrated_discard_ownership_v1 as discard_fixtures

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from integrated_worker_cleanup_v1 import AbortBinding


class FalseAdvanceRegression:

    def test_01_false_success_advance(self):

        operation = self.prepare_transition()

        coordinator = self.coordinator
        registry = coordinator._registry

        captured = []

        binding_before = []

        def fake_advance(handle, ticket, *args, **kwargs):

            binding_key = handle.context.replay_key
            binding_before.append((
                binding_key in coordinator._abort_bindings,
                coordinator._abort_bindings.get(binding_key),
            ))

            snapshot = registry.snapshot(handle)

            self.assertIs(
                snapshot[0], self.source_state
            )

            self.assertIs(
                snapshot[1], OperationState.READY
            )

            self.assertIs(
                registry.owns_ready(handle, ticket),
                True,
            )

            with registry._lock:

                entry = registry._find(handle)

                self.assertIs(entry.ticket, ticket)

            captured.append(
                (handle, ticket, snapshot, entry)
            )

            # Deliberately report success without mutation.
            return True

        with (
            patch.object(
                registry,
                "advance",
                side_effect=fake_advance,
            ) as transition,
            patch.object(
                registry,
                "cancel",
                wraps=registry.cancel,
            ) as cancel,
            patch.object(
                registry,
                "worker_returned",
                wraps=registry.worker_returned,
            ) as worker,
            patch.object(
                registry,
                "verify_abort_binding",
                wraps=registry.verify_abort_binding,
            ) as verify,
            patch.object(
                self.store,
                "abort_reservation",
                wraps=self.store.abort_reservation,
            ) as abort,
            patch.object(
                registry,
                "retire_aborted",
                wraps=registry.retire_aborted,
            ) as retire,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Caller cancellation binding mismatch",
            ):
                operation()

            transition.assert_called_once()

            cancel.assert_not_called()
            worker.assert_not_called()
            verify.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        self.assertEqual(len(captured), 1)

        handle, ticket, snapshot, entry = captured[0]

        key = handle.context.replay_key

        self.assertEqual(
            registry.snapshot(handle),
            snapshot,
        )

        self.assertEqual(registry.count(), 1)

        with registry._lock:

            current = registry._find(handle)

            self.assertIs(current, entry)
            self.assertIs(current.ticket, ticket)

            self.assertIs(
                current.status,
                OperationState.READY,
            )

        self.assertIs(
            registry.owns_ready(handle, ticket),
            True,
        )

        self.assertIs(
            registry.owns_idle(handle),
            False,
        )

        self.assertEqual(len(binding_before), 1)
        existed, previous_binding = binding_before[0]
        if existed:
            self.assertIs(
                coordinator._abort_bindings[key],
                previous_binding,
            )
        else:
            self.assertNotIn(
                key, coordinator._abort_bindings
            )

        self.assertNotIn(
            key, coordinator._candidates
        )

        if hasattr(coordinator, "_m3_candidates"):
            self.assertNotIn(
                key, coordinator._m3_candidates
            )

        if hasattr(coordinator, "_m4_candidates"):
            self.assertNotIn(
                key, coordinator._m4_candidates
            )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertTrue(coordinator.blocked())

        self.assert_blocked_operations(handle)

        self.assert_no_installation()

        self.assertTrue(self.store.integrity())


class FalseDiscardRegression:

    def test_01_false_success_discard(self):

        handle, original, operation = (
            self.prepare_discard()
        )

        coordinator = self.coordinator
        registry = coordinator._registry

        key = handle.context.replay_key

        initial = registry.snapshot(handle)

        original_cancel = registry.cancel
        original_abort = self.store.abort_reservation

        captured = []
        aborts = []

        def fake_discard(current_handle, ticket):

            self.assertIs(current_handle, handle)

            snapshot = registry.snapshot(handle)

            self.assertEqual(
                snapshot,
                (
                    self.target_state,
                    OperationState.READY,
                    initial[2] + 1,
                    initial[3],
                    initial[4],
                ),
            )

            self.assertIs(
                registry.owns_ready(handle, ticket),
                True,
            )

            with registry._lock:

                entry = registry._find(handle)

                self.assertIs(entry.ticket, ticket)

            captured.append(
                (ticket, snapshot, entry)
            )

            # Deliberately retain the exact READY ticket.
            return True

        def checked_cancel(current_handle):

            self.assertIs(current_handle, handle)

            self.assertEqual(len(captured), 1)

            ticket, snapshot, entry = captured[0]

            self.assertEqual(
                registry.snapshot(handle),
                snapshot,
            )

            self.assertIs(
                registry.owns_ready(handle, ticket),
                True,
            )

            with registry._lock:

                self.assertIs(
                    registry._find(handle),
                    entry,
                )

                self.assertIs(entry.ticket, ticket)

            self.assertIs(
                coordinator._candidates[key],
                original,
            )

            self.assertEqual(
                coordinator._abort_bindings[key],
                AbortBinding(
                    state=snapshot[0],
                    operation=snapshot[2],
                    revision=snapshot[3],
                    deadline=snapshot[4],
                ),
            )

            return original_cancel(handle)

        def checked_abort(*args, **kwargs):

            _, snapshot, _ = captured[0]

            self.assertEqual(
                registry.snapshot(handle),
                (
                    snapshot[0],
                    OperationState.ABORT_PENDING,
                    snapshot[2],
                    snapshot[3],
                    snapshot[4],
                ),
            )

            self.assertIs(
                registry.verify_abort_binding(
                    handle,
                    snapshot[0],
                    snapshot[2],
                    snapshot[3],
                    snapshot[4],
                ),
                True,
            )

            self.assertNotIn(
                key, coordinator._candidates
            )

            aborts.append(handle)

            return original_abort(*args, **kwargs)

        with (
            patch.object(
                registry,
                "discard_ready",
                side_effect=fake_discard,
            ) as transition,
            patch.object(
                registry,
                "cancel",
                side_effect=checked_cancel,
            ) as cancel,
            patch.object(
                registry,
                "worker_returned",
                wraps=registry.worker_returned,
            ) as worker,
            patch.object(
                self.store,
                "abort_reservation",
                side_effect=checked_abort,
            ) as abort,
            patch.object(
                registry,
                "retire_aborted",
                wraps=registry.retire_aborted,
            ) as retire,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                self.expected_error,
            ):
                operation()

            transition.assert_called_once()
            cancel.assert_called_once_with(handle)
            worker.assert_not_called()
            abort.assert_called_once()
            retire.assert_called_once()

        self.assertEqual(len(captured), 1)
        self.assertEqual(len(aborts), 1)

        self.assertIsNone(
            registry.snapshot(handle)
        )

        self.assertEqual(registry.count(), 0)

        self.assertNotIn(
            key, coordinator._candidates
        )

        self.assertNotIn(
            key, coordinator._abort_bindings
        )

        self.assertEqual(
            coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assertFalse(coordinator.blocked())

        for counter in (
            "quarantine_count",
            "m3_staged_count",
            "m4_staged_count",
        ):

            if hasattr(coordinator, counter):

                self.assertEqual(
                    getattr(coordinator, counter)(),
                    0,
                )

        self.assert_no_installation()

        self.assertTrue(self.store.integrity())


class InitiatorM1FalseAdvance(FalseAdvanceRegression):

    fixture = advance_fixtures.InitiatorM1Transition

    setUp = fixture.setUp
    start = fixture.start
    replay_states = fixture.replay_states

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    source_state = ProtocolState.IDLE
    target_state = ProtocolState.WAIT_M2


class InitiatorM2FalseAdvance(FalseAdvanceRegression):

    fixture = advance_fixtures.InitiatorM2Transition

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    source_state = ProtocolState.WAIT_M2
    target_state = ProtocolState.WAIT_M4


class ResponderM1FalseAdvance(FalseAdvanceRegression):

    fixture = advance_fixtures.ResponderM1Transition

    setUp = fixture.setUp
    frame = fixture.frame
    context = fixture.context
    new_coordinator = fixture.new_coordinator

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    source_state = ProtocolState.PRE_M2
    target_state = ProtocolState.WAIT_M3


class InitiatorM2FalseDiscard(FalseDiscardRegression):

    fixture = discard_fixtures.InitiatorM2Discard

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_discard = fixture.prepare_discard
    assert_no_installation = fixture.assert_no_installation

    target_state = ProtocolState.WAIT_M2
    expected_error = "M2 retry binding mismatch"


class ResponderM3FalseDiscard(FalseDiscardRegression):

    fixture = discard_fixtures.ResponderM3Discard

    setUp = fixture.setUp
    stage = fixture.stage

    prepare_discard = fixture.prepare_discard
    assert_no_installation = fixture.assert_no_installation

    target_state = ProtocolState.WAIT_M3
    expected_error = "M3 operation binding mismatch"


class TestInitiatorM1AdvanceDelete(
    InitiatorM1FalseAdvance, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1AdvanceWal(
    InitiatorM1FalseAdvance, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2AdvanceDelete(
    InitiatorM2FalseAdvance, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2AdvanceWal(
    InitiatorM2FalseAdvance, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1AdvanceDelete(
    ResponderM1FalseAdvance, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1AdvanceWal(
    ResponderM1FalseAdvance, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2DiscardDelete(
    InitiatorM2FalseDiscard, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2DiscardWal(
    InitiatorM2FalseDiscard, unittest.TestCase
):
    mode = "WAL"


class TestResponderM3DiscardDelete(
    ResponderM3FalseDiscard, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM3DiscardWal(
    ResponderM3FalseDiscard, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
