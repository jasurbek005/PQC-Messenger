"""Hidden ticket after successful registry transition."""

import unittest
from unittest.mock import patch

import test_integrated_false_transition_v1 as fixtures

from integrated_v1 import OperationState

from integrated_worker_cleanup_v1 import AbortBinding


class HiddenTicketRegression:

    def check_hidden_ticket(self, scenario):

        original_candidate = None
        staged_handle = None

        if self.transition_method == "advance":

            operation = self.prepare_transition()

        else:

            (
                staged_handle,
                original_candidate,
                operation,
            ) = self.prepare_discard()

        coordinator = self.coordinator
        registry = coordinator._registry

        original_transition = getattr(
            registry,
            self.transition_method,
        )

        captured = []

        binding_before = []

        def transition_with_hidden_ticket(
            handle, ticket, *args, **kwargs
        ):

            binding_key = handle.context.replay_key
            binding_before.append((
                binding_key in coordinator._abort_bindings,
                coordinator._abort_bindings.get(binding_key),
            ))

            if staged_handle is not None:
                self.assertIs(handle, staged_handle)

            self.assertIs(
                registry.owns_ready(handle, ticket),
                True,
            )

            result = original_transition(
                handle, ticket, *args, **kwargs
            )

            self.assertIs(result, True)

            snapshot = registry.snapshot(handle)

            self.assertIs(
                snapshot[0], self.target_state
            )

            self.assertIs(
                snapshot[1], OperationState.IDLE
            )

            self.assertIs(
                registry.owns_idle(handle),
                True,
            )

            hidden = {
                "original": ticket,
                "object": object(),
                "false": False,
                "zero": 0,
            }[scenario]

            with registry._lock:

                entry = registry._find(handle)

                self.assertIsNotNone(entry)
                self.assertIsNone(entry.ticket)

                entry.ticket = hidden

                self.assertIs(
                    entry.ticket, hidden
                )

            self.assertEqual(
                registry.snapshot(handle),
                snapshot,
            )

            self.assertIs(
                registry.owns_idle(handle),
                False,
            )

            captured.append(
                (
                    handle,
                    ticket,
                    entry,
                    snapshot,
                    hidden,
                )
            )

            return True

        original_owns_idle = registry.owns_idle

        def checked_owns_idle(handle):

            result = original_owns_idle(handle)

            if captured:

                self.assertIs(
                    handle,
                    captured[0][0],
                )

                self.assertIs(result, False)

            return result

        with (
            patch.object(
                registry,
                self.transition_method,
                side_effect=transition_with_hidden_ticket,
            ) as transition,
            patch.object(
                registry,
                "owns_idle",
                side_effect=checked_owns_idle,
            ) as ownership,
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
                "Cancellation IDLE caller ticket mismatch",
            ):
                operation()

            transition.assert_called_once()

            self.assertEqual(len(captured), 1)

            ownership.assert_called_with(
                captured[0][0]
            )

            # Before injection, after injection,
            # and independent coordinator verification.
            self.assertGreaterEqual(
                ownership.call_count, 3
            )

            cancel.assert_not_called()
            worker.assert_not_called()
            verify.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        (
            handle,
            ticket,
            entry,
            snapshot,
            hidden,
        ) = captured[0]

        key = handle.context.replay_key

        try:

            self.assertIsNotNone(ticket)
            self.assertIsNotNone(hidden)

            self.assertEqual(
                registry.snapshot(handle),
                snapshot,
            )

            self.assertEqual(
                registry.count(), 1
            )

            with registry._lock:

                current = registry._find(handle)

                self.assertIs(current, entry)

                self.assertIs(
                    current.ticket,
                    hidden,
                )

                self.assertIs(
                    current.status,
                    OperationState.IDLE,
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

            if self.transition_method == "advance":

                self.assertNotIn(
                    key, coordinator._candidates
                )

            else:

                self.assertIs(
                    coordinator._candidates[key],
                    original_candidate,
                )

            for name in (
                "_m3_candidates",
                "_m4_candidates",
            ):

                if hasattr(coordinator, name):

                    self.assertNotIn(
                        key,
                        getattr(coordinator, name),
                    )

            self.assertEqual(
                self.store.replay_state(handle.context),
                "RESERVED",
            )

            self.assertEqual(
                self.store.pending_count(), 1
            )

            self.assertTrue(
                coordinator.blocked()
            )

            self.assert_blocked_operations(handle)

            self.assert_no_installation()

            self.assertTrue(
                self.store.integrity()
            )

        finally:

            # Restore only the injected field.
            # This is not production recovery.
            with registry._lock:

                entry.ticket = None

        self.assertIs(
            registry.owns_idle(handle),
            True,
        )

        self.assertEqual(
            registry.snapshot(handle),
            snapshot,
        )

        self.assertTrue(
            coordinator.blocked()
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

    def test_01_original_hidden_ticket(self):
        self.check_hidden_ticket("original")

    def test_02_object_hidden_ticket(self):
        self.check_hidden_ticket("object")

    def test_03_false_hidden_ticket(self):
        self.check_hidden_ticket("false")

    def test_04_zero_hidden_ticket(self):
        self.check_hidden_ticket("zero")


class InitiatorM1HiddenTicket(
    HiddenTicketRegression
):

    fixture = fixtures.InitiatorM1FalseAdvance

    setUp = fixture.setUp
    start = fixture.start
    replay_states = fixture.replay_states

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    target_state = fixture.target_state
    transition_method = "advance"


class InitiatorM2HiddenTicket(
    HiddenTicketRegression
):

    fixture = fixtures.InitiatorM2FalseAdvance

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    target_state = fixture.target_state
    transition_method = "advance"


class ResponderM1HiddenTicket(
    HiddenTicketRegression
):

    fixture = fixtures.ResponderM1FalseAdvance

    setUp = fixture.setUp
    frame = fixture.frame
    context = fixture.context
    new_coordinator = fixture.new_coordinator

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    target_state = fixture.target_state
    transition_method = "advance"


class InitiatorM2DiscardHiddenTicket(
    HiddenTicketRegression
):

    fixture = fixtures.InitiatorM2FalseDiscard

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_discard = fixture.prepare_discard
    assert_no_installation = fixture.assert_no_installation

    assert_blocked_operations = (
        fixture.fixture.assert_blocked_operations
    )

    target_state = fixture.target_state
    transition_method = "discard_ready"


class ResponderM3DiscardHiddenTicket(
    HiddenTicketRegression
):

    fixture = fixtures.ResponderM3FalseDiscard

    setUp = fixture.setUp
    stage = fixture.stage

    prepare_discard = fixture.prepare_discard
    assert_no_installation = fixture.assert_no_installation

    assert_blocked_operations = (
        fixture.fixture.assert_blocked_operations
    )

    target_state = fixture.target_state
    transition_method = "discard_ready"


class TestInitiatorM1HiddenDelete(
    InitiatorM1HiddenTicket, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1HiddenWal(
    InitiatorM1HiddenTicket, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2HiddenDelete(
    InitiatorM2HiddenTicket, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2HiddenWal(
    InitiatorM2HiddenTicket, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1HiddenDelete(
    ResponderM1HiddenTicket, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1HiddenWal(
    ResponderM1HiddenTicket, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2DiscardHiddenDelete(
    InitiatorM2DiscardHiddenTicket, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2DiscardHiddenWal(
    InitiatorM2DiscardHiddenTicket, unittest.TestCase
):
    mode = "WAL"


class TestResponderM3DiscardHiddenDelete(
    ResponderM3DiscardHiddenTicket, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM3DiscardHiddenWal(
    ResponderM3DiscardHiddenTicket, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
