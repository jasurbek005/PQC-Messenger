"""Exact READY ticket ownership security regression.

Host research model only.
White-box fault injection, not a remote exploit.
"""

import unittest

from dataclasses import replace
from unittest.mock import patch
from types import SimpleNamespace

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from test_integrated_receive_m3_v1 import (
    ReceiveM3Regression,
)

from test_integrated_receive_m3_adversarial_v1 import (
    M3AdversarialRegression,
)


class TicketIdentityRegression:

    setUp = ReceiveM3Regression.setUp
    stage = ReceiveM3Regression.stage
    assert_aborted = ReceiveM3Regression.assert_aborted

    assert_no_installation = (
        M3AdversarialRegression.assert_no_installation
    )

    def ready(self):
        handle, _, third = self.stage()

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        key = handle.context.replay_key

        ticket, candidate = (
            self.coordinator._m4_candidates[key]
        )

        return handle, ticket, candidate

    def assert_rejected(self, handle):
        before = self.coordinator.snapshot(handle)

        key = handle.context.replay_key

        staged = (
            self.coordinator._m4_candidates[key]
        )

        with patch.object(
            self.store,
            "abort_reservation",
            wraps=self.store.abort_reservation,
        ) as abort:

            with self.assertRaisesRegex(
                RuntimeError,
                "M4 cancellation binding mismatch",
            ):
                self.coordinator.cancel_staged(handle)

            abort.assert_not_called()

        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.snapshot(handle),
            before,
        )

        self.assertIs(
            before[0],
            ProtocolState.WAIT_M3,
        )

        self.assertIs(
            before[1],
            OperationState.READY,
        )

        self.assertIs(
            self.coordinator._m4_candidates[key],
            staged,
        )

        self.assertEqual(
            self.coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )

        self.assert_no_installation()

    def test_01_exact_original_ticket(self):
        handle, ticket, _ = self.ready()

        registry = self.coordinator._registry

        self.assertIs(
            registry.owns_ready(handle, ticket),
            True,
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assertIs(
            registry.owns_ready(handle, ticket),
            False,
        )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_02_same_metadata_forged_ticket(self):
        handle, ticket, candidate = self.ready()

        forged = replace(ticket)

        self.assertIsNot(forged, ticket)

        self.assertEqual(
            vars(forged), vars(ticket)
        )

        self.assertIs(
            self.coordinator._registry.owns_ready(
                handle, forged
            ),
            False,
        )

        self.coordinator._m4_candidates[
            handle.context.replay_key
        ] = (forged, candidate)

        self.assert_rejected(handle)

    def test_03_wrong_ticket_type(self):
        handle, ticket, candidate = self.ready()

        forged = SimpleNamespace(**vars(ticket))

        self.assertEqual(
            vars(forged), vars(ticket)
        )

        self.assertIs(
            self.coordinator._registry.owns_ready(
                handle, forged
            ),
            False,
        )

        self.coordinator._m4_candidates[
            handle.context.replay_key
        ] = (forged, candidate)

        self.assert_rejected(handle)

    def test_04_forged_context_handle(self):
        handle, ticket, _ = self.ready()

        forged = replace(handle)

        self.assertIsNot(forged, handle)

        self.assertIs(
            self.coordinator._registry.owns_ready(
                forged, ticket
            ),
            False,
        )

        self.assertEqual(
            self.coordinator.cancel_staged(forged),
            "NOT_FOUND",
        )

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_05_ownership_rejected(self):
        handle, _, _ = self.ready()

        with patch.object(
            self.coordinator._registry,
            "owns_ready",
            return_value=False,
        ):
            self.assert_rejected(handle)

    def test_06_ambiguous_ownership_result(self):
        handle, _, _ = self.ready()

        with patch.object(
            self.coordinator._registry,
            "owns_ready",
            return_value=1,
        ):
            self.assert_rejected(handle)

    def test_07_expired_original_ticket(self):
        handle, ticket, _ = self.ready()

        self.now = ticket.deadline_ms

        self.assertIs(
            self.coordinator._registry.owns_ready(
                handle, ticket
            ),
            True,
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_08_revoked_original_ticket(self):
        handle, ticket, _ = self.ready()

        self.store.revoke(self.initiator)

        self.assertIs(
            self.coordinator._registry.owns_ready(
                handle, ticket
            ),
            True,
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)
        self.assert_no_installation()


class TestTicketIdentityDelete(
    TicketIdentityRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestTicketIdentityWal(
    TicketIdentityRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
