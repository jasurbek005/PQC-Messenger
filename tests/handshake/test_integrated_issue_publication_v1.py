"""RUNNING abort binding publication fault regression.

Synthetic fault injection.
No production cryptographic certification.
"""

import unittest

from contextlib import ExitStack
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
    OperationTicket,
)

from integrated_worker_cleanup_v1 import AbortBinding

from test_integrated_binding_publication_v1 import (
    FailingBindingMap,
)

from test_integrated_transition_ownership_v1 import (
    InitiatorM2Transition,
    ResponderM1Transition,
)

from test_integrated_m3_binding_adversarial_v1 import (
    M3BindingRegression,
)


class IssuePublicationRegression:

    def check_issue_publication(self, after_write):

        operation = self.prepare_issue()

        coordinator = self.coordinator
        registry = coordinator._registry

        original_issue = registry.issue
        original_cancel = registry.cancel
        original_worker = registry.worker_returned
        original_verify = registry.verify_abort_binding
        original_abort = self.store.abort_reservation
        original_retire = registry.retire_aborted

        captured = []
        attempts = []
        events = []

        def issue(handle, *args, **kwargs):

            before = registry.snapshot(handle)

            self.assertIsNotNone(before)
            self.assertIs(
                before[0], self.issue_state
            )
            self.assertIs(
                before[1], OperationState.IDLE
            )

            key = handle.context.replay_key

            previous = coordinator._abort_bindings.get(key)

            self.assertIs(type(previous), AbortBinding)

            self.assertEqual(
                previous,
                AbortBinding(
                    state=before[0],
                    operation=before[2],
                    revision=before[3],
                    deadline=before[4],
                ),
            )

            ticket = original_issue(
                handle, *args, **kwargs
            )

            self.assertIs(type(ticket), OperationTicket)

            expected = (
                before[0],
                OperationState.RUNNING,
                before[2] + 1,
                before[3],
                before[4],
            )

            self.assertEqual(
                registry.snapshot(handle),
                expected,
            )

            self.assertIs(
                registry.owns_running(handle, ticket),
                True,
            )

            captured.append(
                (handle, ticket, expected, previous)
            )

            events.append("issue")

            return ticket

        def publication(key, value):

            if not captured:
                return False

            self.assertEqual(len(captured), 1)

            handle, ticket, expected, previous = captured[0]

            self.assertEqual(
                key, handle.context.replay_key
            )

            self.assertIs(type(value), AbortBinding)

            self.assertEqual(
                value,
                AbortBinding(
                    state=expected[0],
                    operation=expected[2],
                    revision=expected[3],
                    deadline=expected[4],
                ),
            )

            self.assertEqual(
                registry.snapshot(handle),
                expected,
            )

            self.assertIs(
                registry.owns_running(handle, ticket),
                True,
            )

            self.assertIs(
                failing_map[key], previous
            )

            attempts.append((key, value))
            events.append("publication")

            return True

        failing_map = FailingBindingMap(
            coordinator._abort_bindings,
            publication,
            after_write,
        )

        def checked_cancel(handle):

            expected_handle, ticket, expected, previous = (
                captured[0]
            )

            self.assertIs(handle, expected_handle)

            self.assertEqual(
                registry.snapshot(handle), expected
            )

            self.assertIs(
                registry.owns_running(handle, ticket),
                True,
            )

            key, binding = attempts[0]

            self.assertIs(
                failing_map[key],
                binding if after_write else previous,
            )

            events.append("cancel")

            result = original_cancel(handle)

            self.assertEqual(result, "WAIT_WORKER")

            self.assertIs(
                registry.owns_cancel_pending(
                    handle, ticket
                ),
                True,
            )

            return result

        def checked_worker(handle, ticket):

            expected_handle, expected_ticket, _, _ = (
                captured[0]
            )

            self.assertIs(handle, expected_handle)
            self.assertIs(ticket, expected_ticket)

            self.assertIs(
                registry.owns_cancel_pending(
                    handle, ticket
                ),
                True,
            )

            events.append("worker")

            result = original_worker(handle, ticket)

            self.assertIs(result, True)

            self.assertIs(
                registry.owns_abort_pending(handle),
                True,
            )

            return result

        def checked_verify(
            handle, state, operation, revision, deadline
        ):

            expected_handle, _, expected, _ = captured[0]

            self.assertIs(handle, expected_handle)

            self.assertEqual(
                (state, operation, revision, deadline),
                (
                    expected[0],
                    expected[2],
                    expected[3],
                    expected[4],
                ),
            )

            self.assertIs(
                registry.owns_abort_pending(handle),
                True,
            )

            events.append("verify")

            result = original_verify(
                handle,
                state,
                operation,
                revision,
                deadline,
            )

            self.assertIs(result, True)

            return result

        def checked_abort(context, revision):

            handle, _, expected, _ = captured[0]

            self.assertEqual(context, handle.context)
            self.assertEqual(revision, expected[3])

            self.assertIs(
                registry.owns_abort_pending(handle),
                True,
            )

            events.append("abort")

            result = original_abort(context, revision)

            self.assertEqual(result, "ABORTED")

            return result

        def checked_retire(handle, store):

            expected_handle = captured[0][0]

            self.assertIs(handle, expected_handle)
            self.assertIs(store, self.store)

            self.assertEqual(
                store.replay_state(handle.context),
                "ABORTED",
            )

            events.append("retire")

            result = original_retire(handle, store)

            self.assertEqual(result, "RETIRED")

            return result

        with ExitStack() as stack:

            stack.enter_context(
                patch.object(
                    coordinator,
                    "_abort_bindings",
                    failing_map,
                )
            )

            for name, callback in (
                ("issue", issue),
                ("cancel", checked_cancel),
                ("worker_returned", checked_worker),
                ("verify_abort_binding", checked_verify),
                ("retire_aborted", checked_retire),
            ):

                stack.enter_context(
                    patch.object(
                        registry,
                        name,
                        side_effect=callback,
                    )
                )

            stack.enter_context(
                patch.object(
                    self.store,
                    "abort_reservation",
                    side_effect=checked_abort,
                )
            )

            complete = stack.enter_context(
                patch.object(
                    registry,
                    "complete",
                    wraps=registry.complete,
                )
            )

            advance = stack.enter_context(
                patch.object(
                    registry,
                    "advance",
                    wraps=registry.advance,
                )
            )

            with self.assertRaisesRegex(
                RuntimeError,
                "^Injected abort binding publication failure$",
            ):
                operation()

            complete.assert_not_called()
            advance.assert_not_called()

            self.assertEqual(len(captured), 1)
            self.assertEqual(len(attempts), 1)

            self.assertEqual(
                events,
                [
                    "issue",
                    "publication",
                    "cancel",
                    "worker",
                    "verify",
                    "abort",
                    "retire",
                ],
            )

            handle, ticket, expected, previous = captured[0]
            key = handle.context.replay_key

            self.assertIsNone(
                registry.snapshot(handle)
            )

            self.assertEqual(registry.count(), 0)

            self.assertIs(
                registry.owns_running(handle, ticket),
                False,
            )

            self.assertNotIn(key, failing_map)
            self.assertNotIn(key, coordinator._abort_bindings)

            self.assertNotIn(
                key, coordinator._candidates
            )

            for name in self.additional_candidate_maps:

                self.assertNotIn(
                    key, getattr(coordinator, name)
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

            self.assert_no_installation()

            self.assertTrue(self.store.integrity())

    def test_01_before_issue_binding_write(self):
        self.check_issue_publication(False)

    def test_02_after_issue_binding_write(self):
        self.check_issue_publication(True)


class InitiatorM2IssuePublication(
    IssuePublicationRegression
):

    setUp = InitiatorM2Transition.setUp
    stage = InitiatorM2Transition.stage
    receive = InitiatorM2Transition.receive

    assert_no_installation = (
        InitiatorM2Transition.assert_no_installation
    )

    issue_state = ProtocolState.WAIT_M2

    additional_candidate_maps = ("_m3_candidates",)

    def prepare_issue(self):
        return InitiatorM2Transition.prepare_transition(self)


class ResponderM1IssuePublication(
    IssuePublicationRegression
):

    setUp = ResponderM1Transition.setUp
    frame = ResponderM1Transition.frame
    context = ResponderM1Transition.context
    new_coordinator = ResponderM1Transition.new_coordinator

    assert_no_installation = (
        ResponderM1Transition.assert_no_installation
    )

    issue_state = ProtocolState.PRE_M2

    additional_candidate_maps = ("_m4_candidates",)

    def prepare_issue(self):
        return ResponderM1Transition.prepare_transition(self)


class ResponderM3IssuePublication(
    IssuePublicationRegression
):

    setUp = M3BindingRegression.setUp
    stage = M3BindingRegression.stage

    assert_no_installation = (
        M3BindingRegression.assert_no_installation
    )

    issue_state = ProtocolState.WAIT_M3

    additional_candidate_maps = ("_m4_candidates",)

    def prepare_issue(self):

        handle, original, third = self.stage()

        return lambda: self.coordinator.receive_m3(
            handle, third.frame
        )


class TestInitiatorM2IssuePublicationDelete(
    InitiatorM2IssuePublication, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2IssuePublicationWal(
    InitiatorM2IssuePublication, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1IssuePublicationDelete(
    ResponderM1IssuePublication, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1IssuePublicationWal(
    ResponderM1IssuePublication, unittest.TestCase
):
    mode = "WAL"


class TestResponderM3IssuePublicationDelete(
    ResponderM3IssuePublication, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM3IssuePublicationWal(
    ResponderM3IssuePublication, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
