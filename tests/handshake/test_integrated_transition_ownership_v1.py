"""Post-transition coordinator ownership regression."""

import unittest

from unittest.mock import patch

import test_integrated_worker_ack_adversarial_v1 as fixtures

from integrated_v1 import (
    ProtocolState,
    OperationState,
)


class TransitionOwnershipRegression:

    def check_transition(self, scenario):

        operation = self.prepare_transition()

        registry = self.coordinator._registry
        original_advance = registry.advance

        captured = []

        def advance(handle, ticket, *args, **kwargs):

            result = original_advance(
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

            self.assertTrue(
                registry.owns_idle(handle)
            )

            captured.append(
                (handle, ticket, snapshot)
            )

            return result

        original_owns = registry.owns_idle

        def owns_idle(handle):

            if not captured:
                return original_owns(handle)

            self.assertIs(
                handle, captured[0][0]
            )

            if scenario == "exception":
                raise RuntimeError(
                    "Injected IDLE ownership failure"
                )

            return {
                "false": False,
                "none": None,
                "integer": 1,
                "string": "OK",
            }[scenario]

        with (
            patch.object(
                registry,
                "advance",
                side_effect=advance,
            ) as transition,
            patch.object(
                registry,
                "owns_idle",
                side_effect=owns_idle,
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

            self.assertGreaterEqual(
                ownership.call_count, 2
            )

            cancel.assert_not_called()
            worker.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        handle, ticket, snapshot = captured[0]

        self.assertIsNotNone(ticket)

        self.assertEqual(
            registry.snapshot(handle),
            snapshot,
        )

        self.assertEqual(registry.count(), 1)

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

            self.assertIs(
                entry.status, OperationState.IDLE
            )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assert_blocked_operations(handle)

        self.assert_no_installation()

        self.assertTrue(self.store.integrity())

    def test_01_false_ownership(self):
        self.check_transition("false")

    def test_02_none_ownership(self):
        self.check_transition("none")

    def test_03_integer_ownership(self):
        self.check_transition("integer")

    def test_04_string_ownership(self):
        self.check_transition("string")

    def test_05_ownership_exception(self):
        self.check_transition("exception")


class InitiatorM1Transition(
    TransitionOwnershipRegression
):

    fixture = fixtures.InitiatorM1Acknowledgement

    setUp = fixture.setUp
    start = fixture.start
    replay_states = fixture.replay_states

    assert_blocked_operations = (
        fixture.assert_blocked_operations
    )

    assert_no_installation = (
        fixture.assert_no_installation
    )

    target_state = ProtocolState.WAIT_M2

    def prepare_transition(self):
        return self.start


class InitiatorM2Transition(
    TransitionOwnershipRegression
):

    fixture = fixtures.InitiatorM2Acknowledgement

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    assert_blocked_operations = (
        fixture.assert_blocked_operations
    )

    assert_no_installation = (
        fixture.assert_no_installation
    )

    target_state = ProtocolState.WAIT_M4

    def prepare_transition(self):

        handle, original, frame = self.stage()

        self.original = original
        self.original_handle = handle

        return lambda: self.receive(
            handle, frame
        )


class ResponderM1Transition(
    TransitionOwnershipRegression
):

    fixture = fixtures.ResponderM1Acknowledgement

    setUp = fixture.setUp
    frame = fixture.frame
    context = fixture.context
    new_coordinator = fixture.new_coordinator

    assert_blocked_operations = (
        fixture.assert_blocked_operations
    )

    assert_no_installation = (
        fixture.assert_no_installation
    )

    target_state = ProtocolState.WAIT_M3

    def prepare_transition(self):

        frame = self.frame(1)

        return lambda: (
            self.coordinator.receive_m1(frame)
        )


class TestInitiatorM1TransitionDelete(
    InitiatorM1Transition, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1TransitionWal(
    InitiatorM1Transition, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2TransitionDelete(
    InitiatorM2Transition, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2TransitionWal(
    InitiatorM2Transition, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1TransitionDelete(
    ResponderM1Transition, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1TransitionWal(
    ResponderM1Transition, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
