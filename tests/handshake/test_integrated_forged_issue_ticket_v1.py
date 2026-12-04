"""Forged issue ticket coordinator regression."""

import unittest

from contextlib import ExitStack
from dataclasses import replace
from unittest.mock import patch

import integrated_initiator_v1 as initiator
import integrated_responder_v1 as responder

from integrated_v1 import (
    ProtocolState,
    OperationState,
    OperationTicket,
)

from test_integrated_transition_ownership_v1 import (
    InitiatorM1Transition,
)

from test_integrated_issue_publication_v1 import (
    InitiatorM2IssuePublication,
    ResponderM1IssuePublication,
    ResponderM3IssuePublication,
)


class RecordingBindingMap(dict):

    def __init__(self, original, captured):
        super().__init__(original)
        self.captured = captured
        self.writes = []

    def __setitem__(self, key, value):

        if self.captured:
            self.writes.append((key, value))

        super().__setitem__(key, value)


class ForgedIssueRegression:

    def test_01_forged_issue_ticket(self):

        operation = self.prepare_issue()

        coordinator = self.coordinator
        registry = coordinator._registry

        original_issue = registry.issue
        captured = []

        bindings = RecordingBindingMap(
            coordinator._abort_bindings,
            captured,
        )

        def forged_issue(handle, *args, **kwargs):

            before = registry.snapshot(handle)

            self.assertIsNotNone(before)
            self.assertIs(before[0], self.issue_state)
            self.assertIs(
                before[1], OperationState.IDLE
            )

            key = handle.context.replay_key

            existed = key in bindings
            previous = bindings.get(key)

            ticket = original_issue(
                handle, *args, **kwargs
            )

            self.assertIs(type(ticket), OperationTicket)

            forged = replace(ticket)

            self.assertIs(type(forged), OperationTicket)

            for field in (
                "context",
                "generation",
                "operation",
                "expected_state",
                "revision",
                "deadline_ms",
            ):
                self.assertEqual(
                    getattr(forged, field),
                    getattr(ticket, field),
                )
            self.assertIsNot(forged, ticket)

            self.assertIs(
                registry.owns_running(handle, ticket),
                True,
            )

            self.assertIs(
                registry.owns_running(handle, forged),
                False,
            )

            snapshot = registry.snapshot(handle)

            self.assertEqual(
                snapshot,
                (
                    before[0],
                    OperationState.RUNNING,
                    before[2] + 1,
                    before[3],
                    before[4],
                ),
            )

            captured.append(
                (
                    handle,
                    ticket,
                    forged,
                    snapshot,
                    existed,
                    previous,
                )
            )

            return forged

        with ExitStack() as stack:

            stack.enter_context(
                patch.object(
                    coordinator,
                    "_abort_bindings",
                    bindings,
                )
            )

            issue = stack.enter_context(
                patch.object(
                    registry,
                    "issue",
                    side_effect=forged_issue,
                )
            )

            crypto = stack.enter_context(
                patch.object(
                    self.crypto_module,
                    self.crypto_function,
                    wraps=getattr(
                        self.crypto_module,
                        self.crypto_function,
                    ),
                )
            )

            adapter_crypto = {}

            adapter_methods = {
                "build_m3": ("decapsulate",),
                "build_m2": ("encapsulate",),
            }.get(self.crypto_function, ())

            for name in adapter_methods:
                method = getattr(
                    coordinator._adapter, name
                )

                self.assertTrue(callable(method))

                adapter_crypto[name] = (
                    stack.enter_context(
                        patch.object(
                            coordinator._adapter,
                            name,
                            wraps=method,
                        )
                    )
                )

            guarded = {}

            for name in (
                "cancel",
                "worker_returned",
                "verify_abort_binding",
                "retire_aborted",
                "complete",
                "advance",
            ):

                guarded[name] = stack.enter_context(
                    patch.object(
                        registry,
                        name,
                        wraps=getattr(registry, name),
                    )
                )

            abort = stack.enter_context(
                patch.object(
                    self.store,
                    "abort_reservation",
                    wraps=self.store.abort_reservation,
                )
            )

            with self.assertRaises(RuntimeError):
                operation()

            issue.assert_called_once()

            self.assertEqual(len(captured), 1)

            (
                handle,
                ticket,
                forged,
                snapshot,
                existed,
                previous,
            ) = captured[0]

            key = handle.context.replay_key

            print(
                "FORGED ISSUE OBSERVATION:",
                self.__class__.__name__,
                "crypto_calls=", crypto.call_count,
                "adapter_crypto_calls=",
                {
                    name: mock.call_count
                    for name, mock in adapter_crypto.items()
                },
                "binding_writes=", len(bindings.writes),
                "complete_calls=",
                guarded["complete"].call_count,
                "blocked=", coordinator.blocked(),
            )

            # Independent safety invariants.
            # Subtests report multiple violations.

            with self.subTest(invariant="no_crypto"):
                crypto.assert_not_called()

                for name, mock in adapter_crypto.items():
                    with self.subTest(crypto_method=name):
                        mock.assert_not_called()

            with self.subTest(invariant="no_publication"):
                self.assertEqual(bindings.writes, [])

            with self.subTest(invariant="no_mutation"):

                for name, mock in guarded.items():
                    with self.subTest(method=name):
                        mock.assert_not_called()

                abort.assert_not_called()

            with self.subTest(invariant="binding_identity"):

                if existed:
                    self.assertIn(key, bindings)
                    self.assertIs(bindings[key], previous)
                else:
                    self.assertNotIn(key, bindings)

            with self.subTest(invariant="registry_preserved"):

                self.assertEqual(
                    registry.snapshot(handle),
                    snapshot,
                )

                self.assertEqual(registry.count(), 1)

                self.assertIs(
                    registry.owns_running(handle, ticket),
                    True,
                )

                self.assertIs(
                    registry.owns_running(handle, forged),
                    False,
                )

            with self.subTest(invariant="durable_state"):

                self.assertEqual(
                    self.store.replay_state(handle.context),
                    "RESERVED",
                )

                self.assertEqual(
                    self.store.pending_count(), 1
                )

            with self.subTest(invariant="fail_closed"):
                self.assertTrue(coordinator.blocked())

            with self.subTest(invariant="no_installation"):
                self.assert_no_installation()

            with self.subTest(invariant="store_integrity"):
                self.assertTrue(self.store.integrity())


class InitiatorM1Forged(ForgedIssueRegression):

    setUp = InitiatorM1Transition.setUp
    start = InitiatorM1Transition.start
    replay_states = InitiatorM1Transition.replay_states

    assert_no_installation = (
        InitiatorM1Transition.assert_no_installation
    )

    issue_state = ProtocolState.IDLE
    crypto_module = initiator
    crypto_function = "build_m1"

    def prepare_issue(self):
        return self.start


class InitiatorM2Forged(
    ForgedIssueRegression,
    InitiatorM2IssuePublication,
):

    crypto_module = initiator
    crypto_function = "build_m3"

    # Do not inherit publication test methods.
    test_01_before_issue_binding_write = None
    test_02_after_issue_binding_write = None


class ResponderM1Forged(
    ForgedIssueRegression,
    ResponderM1IssuePublication,
):

    crypto_module = responder
    crypto_function = "build_m2"

    test_01_before_issue_binding_write = None
    test_02_after_issue_binding_write = None


class ResponderM3Forged(
    ForgedIssueRegression,
    ResponderM3IssuePublication,
):

    crypto_module = responder
    crypto_function = "build_m4"

    test_01_before_issue_binding_write = None
    test_02_after_issue_binding_write = None


class TestInitiatorM1ForgedDelete(
    InitiatorM1Forged, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM1ForgedWal(
    InitiatorM1Forged, unittest.TestCase
):
    mode = "WAL"


class TestInitiatorM2ForgedDelete(
    InitiatorM2Forged, unittest.TestCase
):
    mode = "DELETE"


class TestInitiatorM2ForgedWal(
    InitiatorM2Forged, unittest.TestCase
):
    mode = "WAL"


class TestResponderM1ForgedDelete(
    ResponderM1Forged, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM1ForgedWal(
    ResponderM1Forged, unittest.TestCase
):
    mode = "WAL"


class TestResponderM3ForgedDelete(
    ResponderM3Forged, unittest.TestCase
):
    mode = "DELETE"


class TestResponderM3ForgedWal(
    ResponderM3Forged, unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
