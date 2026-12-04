"""Real transition followed by metadata corruption."""

import unittest
from unittest.mock import patch

import test_integrated_false_transition_v1 as fixtures

from integrated_v1 import (
    ProtocolState,
    OperationState,
)


class TransitionMetadataRegression:

    def check_metadata(self, scenario):

        if self.transition_method == "advance":

            operation = self.prepare_transition()

        else:

            _, _, operation = self.prepare_discard()

        coordinator = self.coordinator
        registry = coordinator._registry

        original_transition = getattr(
            registry,
            self.transition_method,
        )

        captured = []

        binding_before = []

        def corrupted_transition(
            handle, ticket, *args, **kwargs
        ):

            binding_key = handle.context.replay_key
            binding_before.append((
                binding_key in coordinator._abort_bindings,
                coordinator._abort_bindings.get(binding_key),
            ))

            self.assertIs(
                registry.owns_ready(handle, ticket),
                True,
            )

            result = original_transition(
                handle, ticket, *args, **kwargs
            )

            self.assertIs(result, True)

            expected = registry.snapshot(handle)

            self.assertIs(
                expected[0], self.target_state
            )

            self.assertIs(
                expected[1], OperationState.IDLE
            )

            self.assertIs(
                registry.owns_idle(handle), True
            )

            with registry._lock:

                entry = registry._find(handle)

                self.assertIsNotNone(entry)
                self.assertIsNone(entry.ticket)

                faults = {
                    "state": (
                        "state",
                        ProtocolState.PRE_M2
                        if self.target_state
                        is not ProtocolState.PRE_M2
                        else ProtocolState.IDLE,
                    ),
                    "operation": (
                        "operation",
                        expected[2] + 1,
                    ),
                    "revision": (
                        "revision",
                        expected[3] + 1,
                    ),
                    "deadline": (
                        "deadline_ms",
                        expected[4] + 1,
                    ),
                    "bool_operation": (
                        "operation",
                        True,
                    ),
                    "bool_revision": (
                        "revision",
                        True,
                    ),
                    "float_deadline": (
                        "deadline_ms",
                        float(expected[4]),
                    ),
                }

                field, value = faults[scenario]

                previous = getattr(entry, field)

                setattr(entry, field, value)

                self.assertIs(
                    getattr(entry, field),
                    value,
                )

            damaged = registry.snapshot(handle)

            captured.append(
                (
                    handle,
                    ticket,
                    entry,
                    expected,
                    damaged,
                    field,
                    value,
                    previous,
                )
            )

            return True

        expected_error = (
            "Invalid cancellation snapshot metadata"
            if scenario in (
                "bool_operation",
                "bool_revision",
                "float_deadline",
            )
            else "Caller cancellation binding mismatch"
        )

        with (
            patch.object(
                registry,
                self.transition_method,
                side_effect=corrupted_transition,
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
                expected_error,
            ):
                operation()

            transition.assert_called_once()

            cancel.assert_not_called()
            worker.assert_not_called()
            verify.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()

        self.assertEqual(len(captured), 1)

        (
            handle,
            ticket,
            entry,
            expected,
            damaged,
            field,
            value,
            previous,
        ) = captured[0]

        key = handle.context.replay_key

        try:

            self.assertIsNotNone(ticket)

            self.assertEqual(
                registry.snapshot(handle),
                damaged,
            )

            self.assertEqual(
                registry.count(), 1
            )

            with registry._lock:

                current = registry._find(handle)

                self.assertIs(current, entry)

                self.assertIsNone(current.ticket)

                self.assertIs(
                    current.status,
                    OperationState.IDLE,
                )

                self.assertIs(
                    getattr(current, field),
                    value,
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

            if self.transition_method == "advance":

                self.assertNotIn(
                    key, coordinator._candidates
                )

            else:

                self.assertIn(
                    key, coordinator._candidates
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

            self.assert_no_installation()

            self.assertTrue(
                self.store.integrity()
            )

        finally:

            # Restore synthetic corruption for fixture cleanup.
            with registry._lock:

                setattr(entry, field, previous)

        self.assertEqual(
            registry.snapshot(handle),
            expected,
        )

        self.assertTrue(
            coordinator.blocked()
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

    def test_01_wrong_protocol_state(self):
        self.check_metadata("state")

    def test_02_wrong_operation(self):
        self.check_metadata("operation")

    def test_03_wrong_revision(self):
        self.check_metadata("revision")

    def test_04_wrong_deadline(self):
        self.check_metadata("deadline")

    def test_05_boolean_operation(self):
        self.check_metadata("bool_operation")

    def test_06_boolean_revision(self):
        self.check_metadata("bool_revision")

    def test_07_float_deadline(self):
        self.check_metadata("float_deadline")


class InitiatorM1Metadata(
    TransitionMetadataRegression
):

    fixture = fixtures.InitiatorM1FalseAdvance

    setUp = fixture.setUp
    start = fixture.start
    replay_states = fixture.replay_states

    prepare_transition = fixture.prepare_transition

    assert_no_installation = fixture.assert_no_installation

    target_state = fixture.target_state

    transition_method = "advance"


class InitiatorM2Metadata(
    TransitionMetadataRegression
):

    fixture = fixtures.InitiatorM2FalseAdvance

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_transition = fixture.prepare_transition

    assert_no_installation = fixture.assert_no_installation

    target_state = fixture.target_state

    transition_method = "advance"


class ResponderM1Metadata(
    TransitionMetadataRegression
):

    fixture = fixtures.ResponderM1FalseAdvance

    setUp = fixture.setUp
    frame = fixture.frame
    context = fixture.context
    new_coordinator = fixture.new_coordinator

    prepare_transition = fixture.prepare_transition

    assert_no_installation = fixture.assert_no_installation

    target_state = fixture.target_state

    transition_method = "advance"


class InitiatorM2DiscardMetadata(
    TransitionMetadataRegression
):

    fixture = fixtures.InitiatorM2FalseDiscard

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_discard = fixture.prepare_discard

    assert_no_installation = fixture.assert_no_installation

    target_state = fixture.target_state

    transition_method = "discard_ready"


class ResponderM3DiscardMetadata(
    TransitionMetadataRegression
):

    fixture = fixtures.ResponderM3FalseDiscard

    setUp = fixture.setUp
    stage = fixture.stage

    prepare_discard = fixture.prepare_discard

    assert_no_installation = fixture.assert_no_installation

    target_state = fixture.target_state

    transition_method = "discard_ready"


class TestInitiatorM1MetadataDelete(
    InitiatorM1Metadata, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1MetadataWal(
    InitiatorM1Metadata, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2MetadataDelete(
    InitiatorM2Metadata, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2MetadataWal(
    InitiatorM2Metadata, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1MetadataDelete(
    ResponderM1Metadata, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1MetadataWal(
    ResponderM1Metadata, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2DiscardMetadataDelete(
    InitiatorM2DiscardMetadata, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2DiscardMetadataWal(
    InitiatorM2DiscardMetadata, unittest.TestCase
):
    mode = "WAL"


class TestResponderM3DiscardMetadataDelete(
    ResponderM3DiscardMetadata, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM3DiscardMetadataWal(
    ResponderM3DiscardMetadata, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
