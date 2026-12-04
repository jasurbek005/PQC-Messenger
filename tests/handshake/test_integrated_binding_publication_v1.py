"""Abort binding publication fault reproduction."""

import unittest
from unittest.mock import patch

import test_integrated_false_transition_v1 as fixtures

from integrated_v1 import OperationState
from integrated_worker_cleanup_v1 import AbortBinding


class FailingBindingMap(dict):

    def __init__(self, original, callback, after_write):
        super().__init__(original)
        self.callback = callback
        self.after_write = after_write

    def __setitem__(self, key, value):

        if self.callback(key, value):

            if self.after_write:
                super().__setitem__(key, value)

            raise RuntimeError(
                "Injected abort binding publication failure"
            )

        super().__setitem__(key, value)


class BindingPublicationRegression:

    def check_publication(self, after_write):

        operation = self.prepare_transition()

        coordinator = self.coordinator
        registry = coordinator._registry

        original_advance = registry.advance

        captured = []
        attempts = []

        def advance(handle, ticket, *args, **kwargs):

            self.assertIs(
                registry.owns_ready(handle, ticket),
                True,
            )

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

            self.assertIs(
                registry.owns_idle(handle), True
            )

            captured.append(
                (handle, ticket, snapshot)
            )

            return result

        def before_write(key, value):

            if not captured:
                return False

            handle, ticket, snapshot = captured[0]

            self.assertEqual(
                key, handle.context.replay_key
            )

            self.assertEqual(
                value,
                AbortBinding(
                    state=snapshot[0],
                    operation=snapshot[2],
                    revision=snapshot[3],
                    deadline=snapshot[4],
                ),
            )

            self.assertIs(
                registry.owns_idle(handle),
                True,
            )

            attempts.append(
                (
                    key,
                    value,
                    key in failing_map,
                    failing_map.get(key),
                )
            )

            return True

        failing_map = FailingBindingMap(
            coordinator._abort_bindings,
            before_write,
            after_write,
        )

        with (
            patch.object(
                coordinator,
                "_abort_bindings",
                failing_map,
            ),
            patch.object(
                registry,
                "advance",
                side_effect=advance,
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

            # Verified IDLE ownership permits cleanup.
            # Preserve the original publication failure.
            with self.assertRaisesRegex(
                RuntimeError,
                "^Injected abort binding publication failure$",
            ) as raised:
                operation()

            self.assertIs(
                type(raised.exception), RuntimeError
            )

            transition.assert_called_once()

            self.assertEqual(len(captured), 1)
            self.assertEqual(len(attempts), 1)

            cancel.assert_called_once()
            worker.assert_not_called()
            verify.assert_called_once()
            abort.assert_called_once()
            retire.assert_called_once()

            handle, ticket, snapshot = captured[0]

            key, binding, existed, previous = attempts[0]

            self.assertIsNotNone(ticket)

            self.assertIsNone(
                registry.snapshot(handle)
            )

            self.assertEqual(registry.count(), 0)

            self.assertIs(
                registry.owns_idle(handle), False
            )

            with registry._lock:
                self.assertIsNone(
                    registry._find(handle)
                )

            self.assertNotIn(key, failing_map)
            self.assertNotIn(
                key, coordinator._abort_bindings
            )

            cancel.assert_called_once_with(handle)

            verify.assert_called_once_with(
                handle,
                snapshot[0],
                snapshot[2],
                snapshot[3],
                snapshot[4],
            )


            self.assertNotIn(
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

            self.assertEqual(
                self.store.replay_state(handle.context),
                "ABORTED",
            )

            self.assertEqual(
                self.store.pending_count(), 0
            )

            self.assertEqual(
                coordinator.staged_count(), 0
            )

            self.assertFalse(coordinator.blocked())

            for counter in (
                "quarantine_count",
                "m3_staged_count",
                "m4_staged_count",
            ):
                if hasattr(coordinator, counter):
                    self.assertEqual(
                        getattr(coordinator, counter)(), 0
                    )

            self.assert_no_installation()

            self.assertTrue(self.store.integrity())

    def test_01_before_binding_write(self):
        self.check_publication(False)

    def test_02_after_binding_write(self):
        self.check_publication(True)


class InitiatorM1Publication(
    BindingPublicationRegression
):

    fixture = fixtures.InitiatorM1FalseAdvance

    setUp = fixture.setUp
    start = fixture.start
    replay_states = fixture.replay_states

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    target_state = fixture.target_state


class InitiatorM2Publication(
    BindingPublicationRegression
):

    fixture = fixtures.InitiatorM2FalseAdvance

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_transition = fixture.prepare_transition
    assert_no_installation = fixture.assert_no_installation
    assert_blocked_operations = fixture.assert_blocked_operations

    target_state = fixture.target_state


class ResponderM1Publication(
    BindingPublicationRegression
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


class TestInitiatorM1PublicationDelete(
    InitiatorM1Publication, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1PublicationWal(
    InitiatorM1Publication, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2PublicationDelete(
    InitiatorM2Publication, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2PublicationWal(
    InitiatorM2Publication, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1PublicationDelete(
    ResponderM1Publication, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1PublicationWal(
    ResponderM1Publication, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
