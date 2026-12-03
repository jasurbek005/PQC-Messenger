"""Cleanup after independently verified IDLE transition."""

import unittest

from unittest.mock import patch

import test_integrated_transition_ownership_v1 as fixtures

from integrated_v1 import OperationState

from integrated_worker_cleanup_v1 import AbortBinding


FAILURE = "Injected candidate publication failure"


class FailingPublication(dict):

    def __init__(self, original, before_failure):
        super().__init__(original)
        self.before_failure = before_failure
        self.attempts = 0

    def __setitem__(self, key, value):

        self.attempts += 1

        self.before_failure(key, value)

        raise RuntimeError(FAILURE)


class PostTransitionCleanupRegression:

    def test_01_publication_failure_cleanup(self):

        operation = self.prepare_transition()

        coordinator = self.coordinator
        registry = coordinator._registry

        original_advance = registry.advance
        original_cancel = registry.cancel
        original_abort = self.store.abort_reservation

        captured = []
        published = []
        aborts = []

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

            self.assertIs(
                registry.owns_idle(handle), True
            )

            captured.append(
                (handle, ticket, snapshot)
            )

            return True

        def before_failure(key, value):

            self.assertEqual(len(captured), 1)

            handle, ticket, snapshot = captured[0]

            self.assertEqual(
                key, handle.context.replay_key
            )

            self.assertIsNotNone(value)

            self.assertIsNotNone(ticket)

            self.assertEqual(
                registry.snapshot(handle),
                snapshot,
            )

            self.assertIs(
                registry.owns_idle(handle), True
            )

            binding = coordinator._abort_bindings[key]

            self.assertIs(
                type(binding), AbortBinding
            )

            self.assertEqual(
                binding,
                AbortBinding(
                    state=snapshot[0],
                    operation=snapshot[2],
                    revision=snapshot[3],
                    deadline=snapshot[4],
                ),
            )

            published.append(key)

        def checked_cancel(handle):

            self.assertEqual(len(published), 1)

            expected_handle, _, snapshot = (
                captured[0]
            )

            self.assertIs(
                handle, expected_handle
            )

            self.assertEqual(
                registry.snapshot(handle),
                snapshot,
            )

            self.assertIs(
                registry.owns_idle(handle), True
            )

            return original_cancel(handle)

        def checked_abort(*args, **kwargs):

            handle, _, snapshot = captured[0]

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

            aborts.append(handle)

            return original_abort(
                *args, **kwargs
            )

        failing_map = FailingPublication(
            getattr(
                coordinator,
                self.publication_map,
            ),
            before_failure,
        )

        with (
            patch.object(
                coordinator,
                self.publication_map,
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
                RuntimeError, FAILURE
            ):
                operation()

            transition.assert_called_once()

            cancel.assert_called_once()

            worker.assert_not_called()

            abort.assert_called_once()

            retire.assert_called_once()

            self.assertEqual(
                failing_map.attempts, 1
            )

            self.assertEqual(len(aborts), 1)

            handle, _, _ = captured[0]

            key = handle.context.replay_key

            self.assertNotIn(
                key, failing_map
            )

            self.assertNotIn(
                key, coordinator._candidates
            )

            self.assertNotIn(
                key, coordinator._abort_bindings
            )

            self.assertIsNone(
                registry.snapshot(handle)
            )

            self.assertEqual(
                registry.count(), 0
            )

            self.assertEqual(
                coordinator.staged_count(), 0
            )

            self.assertEqual(
                self.store.pending_count(), 0
            )

            self.assertEqual(
                self.store.replay_state(
                    handle.context
                ),
                "ABORTED",
            )

            self.assertFalse(
                coordinator.blocked()
            )

            self.assert_no_installation()

            self.assertTrue(
                self.store.integrity()
            )

            if hasattr(
                coordinator,
                "quarantine_count",
            ):
                self.assertEqual(
                    coordinator.quarantine_count(),
                    0,
                )

            if hasattr(
                coordinator,
                "m3_staged_count",
            ):
                self.assertEqual(
                    coordinator.m3_staged_count(),
                    0,
                )

            if hasattr(
                coordinator,
                "m4_staged_count",
            ):
                self.assertEqual(
                    coordinator.m4_staged_count(),
                    0,
                )


class InitiatorM1Cleanup(
    PostTransitionCleanupRegression
):

    fixture = fixtures.InitiatorM1Transition

    setUp = fixture.setUp
    start = fixture.start
    replay_states = fixture.replay_states

    prepare_transition = (
        fixture.prepare_transition
    )

    assert_no_installation = (
        fixture.assert_no_installation
    )

    target_state = fixture.target_state

    publication_map = "_candidates"


class InitiatorM2Cleanup(
    PostTransitionCleanupRegression
):

    fixture = fixtures.InitiatorM2Transition

    setUp = fixture.setUp
    stage = fixture.stage
    receive = fixture.receive

    prepare_transition = (
        fixture.prepare_transition
    )

    assert_no_installation = (
        fixture.assert_no_installation
    )

    target_state = fixture.target_state

    publication_map = "_m3_candidates"


class ResponderM1Cleanup(
    PostTransitionCleanupRegression
):

    fixture = fixtures.ResponderM1Transition

    setUp = fixture.setUp
    frame = fixture.frame
    context = fixture.context
    new_coordinator = fixture.new_coordinator

    prepare_transition = (
        fixture.prepare_transition
    )

    assert_no_installation = (
        fixture.assert_no_installation
    )

    target_state = fixture.target_state

    publication_map = "_candidates"


class TestInitiatorM1CleanupDelete(
    InitiatorM1Cleanup, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1CleanupWal(
    InitiatorM1Cleanup, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2CleanupDelete(
    InitiatorM2Cleanup, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2CleanupWal(
    InitiatorM2Cleanup, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1CleanupDelete(
    ResponderM1Cleanup, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1CleanupWal(
    ResponderM1Cleanup, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
