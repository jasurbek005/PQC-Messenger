"""Coordinator discard ownership adversarial regression."""

import unittest

from unittest.mock import patch

import test_integrated_worker_ack_adversarial_v1 as fixtures
import test_integrated_m3_binding_adversarial_v1 as m3_fixtures

from integrated_v1 import (
    ProtocolState,
    OperationState,
)


class DiscardOwnershipRegression:

    def check_discard(self, scenario):

        handle, original, operation = (
            self.prepare_discard()
        )

        coordinator = self.coordinator
        registry = coordinator._registry

        key = handle.context.replay_key

        original_discard = registry.discard_ready
        original_owns = registry.owns_idle

        initial = registry.snapshot(handle)

        captured = []

        def discard(current_handle, ticket):

            self.assertIs(
                current_handle, handle
            )

            self.assertIs(
                registry.owns_ready(
                    handle, ticket
                ),
                True,
            )

            result = original_discard(
                handle, ticket
            )

            self.assertIs(result, True)

            snapshot = registry.snapshot(handle)

            self.assertEqual(
                snapshot,
                (
                    self.target_state,
                    OperationState.IDLE,
                    initial[2] + 1,
                    initial[3],
                    initial[4],
                ),
            )

            self.assertIs(
                original_owns(handle), True
            )

            captured.append(
                (ticket, snapshot)
            )

            return True

        def owns_idle(current_handle):

            if not captured:
                return original_owns(
                    current_handle
                )

            self.assertIs(
                current_handle, handle
            )

            if scenario == "exception":
                raise RuntimeError(
                    "Injected discard ownership failure"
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
                "discard_ready",
                side_effect=discard,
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

            self.assertEqual(
                len(captured), 1
            )

            ownership.assert_called_with(
                handle
            )

            cancel.assert_not_called()
            worker.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        ticket, snapshot = captured[0]

        self.assertIsNotNone(ticket)

        self.assertEqual(
            registry.snapshot(handle),
            snapshot,
        )

        self.assertEqual(
            registry.count(), 1
        )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)

            self.assertIsNone(
                entry.ticket
            )

            self.assertIs(
                entry.status,
                OperationState.IDLE,
            )

        binding = coordinator._abort_bindings[key]

        self.assertIs(
            binding.state,
            self.target_state,
        )

        self.assertEqual(
            binding.operation,
            snapshot[2],
        )

        self.assertEqual(
            binding.revision,
            snapshot[3],
        )

        self.assertEqual(
            binding.deadline,
            snapshot[4],
        )

        self.assertIs(
            coordinator._candidates[key],
            original,
        )

        self.assertEqual(
            coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(
                handle.context
            ),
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

    def test_01_false_ownership(self):
        self.check_discard("false")

    def test_02_none_ownership(self):
        self.check_discard("none")

    def test_03_integer_ownership(self):
        self.check_discard("integer")

    def test_04_string_ownership(self):
        self.check_discard("string")

    def test_05_ownership_exception(self):
        self.check_discard("exception")


class InitiatorM2Discard(
    DiscardOwnershipRegression
):

    fixture = fixtures.InitiatorM2Acknowledgement

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    assert_no_installation = (
        fixture.assert_no_installation
    )

    assert_blocked_operations = (
        fixture.assert_blocked_operations
    )

    target_state = ProtocolState.WAIT_M2

    def prepare_discard(self):

        handle, original, frame = self.stage()

        damaged = (
            frame[:-1]
            + bytes([frame[-1] ^ 1])
        )

        return (
            handle,
            original,
            lambda: self.receive(
                handle, damaged
            ),
        )


class ResponderM3Discard(
    DiscardOwnershipRegression
):

    fixture = m3_fixtures.M3BindingRegression

    setUp = fixture.setUp
    stage = fixture.stage

    assert_no_installation = (
        fixture.assert_no_installation
    )

    assert_blocked_operations = (
        fixture.assert_blocked
    )

    target_state = ProtocolState.WAIT_M3

    def prepare_discard(self):

        handle, original, third = self.stage()

        damaged = m3_fixtures.mutate(
            third.frame, 44
        )

        return (
            handle,
            original,
            lambda: self.coordinator.receive_m3(
                handle, damaged
            ),
        )


class TestInitiatorM2DiscardDelete(
    InitiatorM2Discard, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2DiscardWal(
    InitiatorM2Discard, unittest.TestCase
):
    mode = "WAL"


class TestResponderM3DiscardDelete(
    ResponderM3Discard, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM3DiscardWal(
    ResponderM3Discard, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
