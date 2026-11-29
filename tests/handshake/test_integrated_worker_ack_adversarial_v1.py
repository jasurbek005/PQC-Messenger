"""Coordinator worker acknowledgement adversarial regression.

Synthetic cryptography and logical ownership only.
Persistent SQLite DELETE and WAL modes.
No production security certification.
"""

import unittest

from contextlib import ExitStack
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from test_integrated_initiator_ownership_v1 import (
    InitiatorOwnershipRegression,
)

from test_integrated_m2_adversarial_v1 import (
    M2AdversarialRegression,
)

from test_integrated_responder_adversarial_v1 import (
    ResponderAdversarial,
)


class AcknowledgementRegression:

    def assert_no_installation(self):
        with self.store.writer() as db:
            for table in ("intent", "session"):
                count = db.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]

                self.assertEqual(count, 0)

    def check_acknowledgement(self, scenario):

        operation, failure, fault = self.prepare()

        registry = self.coordinator._registry
        original_worker = registry.worker_returned
        captured = []

        def acknowledge(handle, ticket):

            captured.append((handle, ticket))

            self.assertEqual(
                registry.snapshot(handle),
                (
                    self.expected_state,
                    OperationState.CANCEL_PENDING,
                    ticket.operation,
                    ticket.revision,
                    ticket.deadline_ms,
                ),
            )

            if scenario == "valid":
                return original_worker(handle, ticket)

            if scenario == "retained_ticket":
                with registry._lock:
                    entry = registry._find(handle)

                    self.assertIsNotNone(entry)
                    self.assertIs(entry.ticket, ticket)

                    entry.status = OperationState.ABORT_PENDING

                return True

            if scenario == "exception":
                raise RuntimeError(
                    "Injected acknowledgement failure"
                )

            return {
                "false": False,
                "none": None,
                "integer": 1,
                "string": "OK",
                "false_success": True,
            }[scenario]

        expected_error = {
            "valid": failure,
            "false": "Worker acknowledgement failed",
            "none": "Worker acknowledgement failed",
            "integer": "Worker acknowledgement failed",
            "string": "Worker acknowledgement failed",
            "false_success": "Abort state mismatch",
            "retained_ticket": "Abort ownership unresolved",
            "exception": "Injected acknowledgement failure",
        }[scenario]

        with ExitStack() as stack:

            stack.enter_context(fault)

            worker = stack.enter_context(
                patch.object(
                    registry,
                    "worker_returned",
                    side_effect=acknowledge,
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

            with self.assertRaisesRegex(
                RuntimeError,
                expected_error,
            ):
                operation()

            worker.assert_called_once()

            self.assertEqual(len(captured), 1)

            handle, ticket = captured[0]

            worker.assert_called_once_with(
                handle, ticket
            )

            if scenario == "valid":

                abort.assert_called_once_with(
                    handle.context,
                    ticket.revision,
                )

                retire.assert_called_once_with(
                    handle, self.store
                )

            else:
                abort.assert_not_called()
                retire.assert_not_called()

        if scenario == "valid":

            self.assertFalse(
                self.coordinator.blocked()
            )

            self.assertEqual(
                self.coordinator.registry_count(), 0
            )

            self.assertIsNone(
                registry.snapshot(handle)
            )

            self.assertEqual(
                self.store.replay_state(handle.context),
                "ABORTED",
            )

            self.assertEqual(
                self.store.pending_count(), 0
            )

            self.assert_success_cleanup(handle)

        else:

            self.assertTrue(
                self.coordinator.blocked()
            )

            self.assertEqual(
                self.coordinator.registry_count(), 1
            )

            expected_status = (
                OperationState.ABORT_PENDING
                if scenario == "retained_ticket"
                else OperationState.CANCEL_PENDING
            )

            self.assertEqual(
                registry.snapshot(handle),
                (
                    self.expected_state,
                    expected_status,
                    ticket.operation,
                    ticket.revision,
                    ticket.deadline_ms,
                ),
            )

            if scenario == "retained_ticket":
                with registry._lock:
                    entry = registry._find(handle)
                    self.assertIsNotNone(entry)
                    self.assertIs(entry.ticket, ticket)

                self.assertIs(
                    registry.verify_abort_binding(
                        handle,
                        self.expected_state,
                        ticket.operation,
                        ticket.revision,
                        ticket.deadline_ms,
                    ),
                    False,
                )

            self.assertEqual(
                self.store.replay_state(handle.context),
                "RESERVED",
            )

            self.assertEqual(
                self.store.pending_count(), 1
            )

            self.assert_retained(handle)
            self.assert_blocked_operations(handle)

        self.assert_no_installation()
        self.assertTrue(self.store.integrity())

    def test_01_valid_acknowledgement(self):
        self.check_acknowledgement("valid")

    def test_02_false_acknowledgement(self):
        self.check_acknowledgement("false")

    def test_03_none_acknowledgement(self):
        self.check_acknowledgement("none")

    def test_04_integer_acknowledgement(self):
        self.check_acknowledgement("integer")

    def test_05_string_acknowledgement(self):
        self.check_acknowledgement("string")

    def test_06_false_success(self):
        self.check_acknowledgement("false_success")

    def test_07_worker_exception(self):
        self.check_acknowledgement("exception")

    def test_08_retained_worker_ticket(self):
        self.check_acknowledgement("retained_ticket")


class InitiatorM1Acknowledgement(
    AcknowledgementRegression
):

    setUp = InitiatorOwnershipRegression.setUp
    start = InitiatorOwnershipRegression.start
    replay_states = (
        InitiatorOwnershipRegression.replay_states
    )

    assert_clean_abort = (
        InitiatorOwnershipRegression.assert_clean_abort
    )

    assert_quarantined = (
        InitiatorOwnershipRegression.assert_quarantined
    )

    expected_state = ProtocolState.IDLE

    def prepare(self):

        failure = "Injected M1 completion failure"

        fault = patch.object(
            self.coordinator._registry,
            "complete",
            side_effect=RuntimeError(failure),
        )

        return self.start, failure, fault

    def assert_success_cleanup(self, handle):
        self.assert_clean_abort()

    def assert_retained(self, handle):

        self.assert_quarantined(attempts=0)

        self.assertIs(
            self.coordinator._quarantine[
                handle.context.replay_key
            ],
            self.adapter.live[0],
        )

    def assert_blocked_operations(self, handle):

        self.assertEqual(
            self.start(),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            self.coordinator.receive_m2(handle, b""),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )


class InitiatorM2Acknowledgement(
    AcknowledgementRegression
):

    setUp = M2AdversarialRegression.setUp
    stage = M2AdversarialRegression.stage
    receive = M2AdversarialRegression.receive
    assert_aborted = (
        M2AdversarialRegression.assert_aborted
    )

    expected_state = ProtocolState.WAIT_M2

    def prepare(self):

        handle, original, frame = self.stage()

        self.original = original
        self.original_handle = handle

        failure = "Injected decapsulation failure"

        fault = patch.object(
            self.adapter,
            "decapsulate",
            side_effect=RuntimeError(failure),
        )

        return (
            lambda: self.receive(handle, frame),
            failure,
            fault,
        )

    def assert_success_cleanup(self, handle):

        self.assertIs(handle, self.original_handle)

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
        )

        self.assertEqual(len(self.adapter.live), 0)

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(
            self.adapter.destroyed, 1
        )

    def assert_retained(self, handle):

        self.assertIs(handle, self.original_handle)

        key = handle.context.replay_key

        self.assertIs(
            self.coordinator._candidates[key],
            self.original,
        )

        self.assertNotIn(
            key, self.coordinator._m3_candidates
        )

        self.assertEqual(
            self.coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 0
        )

        self.assertEqual(
            self.adapter.destroyed, 0
        )

        self.assertEqual(len(self.adapter.live), 1)

        self.assertIs(
            self.adapter.live[0],
            self.original.ephemeral_handle,
        )

    def assert_blocked_operations(self, handle):

        self.assertEqual(
            self.coordinator.start(self.peer),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            self.coordinator.receive_m2(handle, b""),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )


class ResponderM1Acknowledgement(
    AcknowledgementRegression
):

    setUp = ResponderAdversarial.setUp
    frame = ResponderAdversarial.frame
    context = ResponderAdversarial.context
    new_coordinator = (
        ResponderAdversarial.new_coordinator
    )

    assert_empty = ResponderAdversarial.assert_empty

    expected_state = ProtocolState.PRE_M2

    def prepare(self):

        frame = self.frame(1)

        failure = "Injected encapsulation failure"

        fault = patch.object(
            self.adapter,
            "encapsulate",
            side_effect=RuntimeError(failure),
        )

        return (
            lambda: self.coordinator.receive_m1(frame),
            failure,
            fault,
        )

    def assert_success_cleanup(self, handle):

        self.assertEqual(
            handle.context, self.context(1)
        )

        self.assert_empty()

    def assert_retained(self, handle):

        self.assertEqual(
            handle.context, self.context(1)
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.m4_staged_count(), 0
        )

        self.assertEqual(
            self.coordinator._candidates, {}
        )

        self.assertEqual(
            self.coordinator._m4_candidates, {}
        )

    def assert_blocked_operations(self, handle):

        self.assertEqual(
            self.coordinator.receive_m1(self.frame(2)),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            self.coordinator.receive_m3(handle, b""),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )


class TestInitiatorM1AckDelete(
    InitiatorM1Acknowledgement,
    unittest.TestCase,
):
    mode = "DELETE"


class TestInitiatorM1AckWal(
    InitiatorM1Acknowledgement,
    unittest.TestCase,
):
    mode = "WAL"


class TestInitiatorM2AckDelete(
    InitiatorM2Acknowledgement,
    unittest.TestCase,
):
    mode = "DELETE"


class TestInitiatorM2AckWal(
    InitiatorM2Acknowledgement,
    unittest.TestCase,
):
    mode = "WAL"


class TestResponderM1AckDelete(
    ResponderM1Acknowledgement,
    unittest.TestCase,
):
    mode = "DELETE"


class TestResponderM1AckWal(
    ResponderM1Acknowledgement,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
