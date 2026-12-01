"""WAIT_M4 cancellation regression.

White-box synthetic staging fixture.
Not an integrated receive_m2 security test.
"""

import unittest

from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
    OperationState,
)

from integrated_worker_cleanup_v1 import AbortBinding

from integrated_m2_v1 import build_m2
from integrated_m3_v1 import build_m3

from test_integrated_initiator_ownership_v1 import (
    InitiatorOwnershipRegression,
)


class WaitM4CancellationRegression:

    setUp = InitiatorOwnershipRegression.setUp

    def stage(self):

        status, handle = self.coordinator.start(
            self.peer
        )

        self.assertEqual(status, "M1_STAGED")

        context = handle.context
        key = context.replay_key

        original = self.coordinator._candidates[key]

        responder_context = ContextIdentity(
            Role.RESPONDER,
            self.peer,
            self.local,
            context.handshake_id,
        )

        secret = bytes(range(32))

        second = build_m2(
            self.adapter,
            responder_context,
            self.peer,
            original.frame,
            b"C" * 1120,
            secret,
        )

        status, third = build_m3(
            self.adapter,
            context,
            original.frame,
            second.frame,
            secret,
        )

        self.assertEqual(status, "M3_BUILT")

        registry = self.coordinator._registry

        binding = (
            self.coordinator._abort_bindings[key]
        )

        self.assertIs(
            type(binding), AbortBinding
        )

        self.assertIs(
            binding.state,
            ProtocolState.WAIT_M2,
        )

        self.assertEqual(binding.operation, 1)

        revision = binding.revision

        self.assertEqual(
            registry.snapshot(handle),
            (
                ProtocolState.WAIT_M2,
                OperationState.IDLE,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        # Inspect registry API before constructing
        # the synthetic state transition.
        import inspect

        def invoke(method, ticket=None):

            values = {
                "handle": handle,
                "revision": revision,
                "current_revision": revision,
                "now_ms": self.now,
                "ticket": ticket,
                "returned": ticket,
                "returned_ticket": ticket,
            }

            args = {}

            for name in inspect.signature(
                method
            ).parameters:

                if name not in values:
                    raise RuntimeError(
                        "Unknown registry parameter: "
                        + name
                    )

                args[name] = values[name]

            return method(**args)

        issued = invoke(registry.issue)

        if isinstance(issued, tuple):
            ticket = issued[-1]
        else:
            ticket = issued

        self.assertIsNotNone(ticket)

        binding = replace(
            binding,
            operation=binding.operation + 1,
        )

        self.coordinator._abort_bindings[key] = binding

        self.assertEqual(
            ticket.operation,
            binding.operation,
        )

        self.assertEqual(
            ticket.revision,
            binding.revision,
        )

        self.assertEqual(
            ticket.deadline_ms,
            binding.deadline,
        )

        self.assertEqual(
            ticket.context, context
        )

        self.assertEqual(
            ticket.generation,
            handle.generation,
        )

        self.assertIs(
            ticket.expected_state,
            ProtocolState.WAIT_M2,
        )

        self.assertEqual(
            registry.snapshot(handle),
            (
                ProtocolState.WAIT_M2,
                OperationState.RUNNING,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        self.assertIs(
            invoke(registry.complete, ticket),
            True,
        )

        self.assertEqual(
            registry.snapshot(handle)[1],
            OperationState.READY,
        )

        self.adapter.destroy_ephemeral(
            original.ephemeral_handle
        )

        del self.coordinator._candidates[key]

        self.assertIs(
            invoke(registry.advance, ticket),
            True,
        )

        binding = replace(
            binding,
            state=ProtocolState.WAIT_M4,
        )

        self.coordinator._abort_bindings[key] = binding

        self.assertEqual(
            registry.snapshot(handle),
            (
                ProtocolState.WAIT_M4,
                OperationState.IDLE,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        self.coordinator._m3_candidates[key] = third

        self.assertEqual(
            registry.snapshot(handle)[0],
            ProtocolState.WAIT_M4,
        )

        self.assertEqual(
            registry.snapshot(handle)[1],
            OperationState.IDLE,
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 1
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(len(self.adapter.live), 0)

        return handle, original

    def cancel(self, handle):

        return self.coordinator.cancel_staged(
            handle
        )

    def assert_empty(self, handle):

        self.assertNotIn(
            handle.context.replay_key,
            self.coordinator._abort_bindings,
        )

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 0
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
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

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(len(self.adapter.live), 0)

        self.assertTrue(self.store.integrity())

    def assert_blocked(self, handle, replay):

        self.assertIn(
            handle.context.replay_key,
            self.coordinator._abort_bindings,
        )

        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(
                handle.context
            ),
            replay,
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(
            self.coordinator.start(self.peer),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertTrue(self.store.integrity())

    def test_01_normal_cancellation(self):

        handle, _ = self.stage()

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        self.assert_empty(handle)

    def test_02_duplicate_cancellation(self):

        handle, _ = self.stage()

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        self.assertEqual(
            self.cancel(handle), "NOT_FOUND"
        )

        self.assert_empty(handle)

    def test_03_forged_handle(self):

        handle, _ = self.stage()

        self.assertEqual(
            self.cancel(replace(handle)),
            "NOT_FOUND",
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 1
        )

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        self.assert_empty(handle)

    def test_04_expired_context(self):

        handle, _ = self.stage()

        self.now = (
            self.coordinator.snapshot(handle)[4]
        )

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        self.assert_empty(handle)

    def test_05_revoked_peer(self):

        handle, _ = self.stage()

        self.store.revoke(self.peer)

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        self.assert_empty(handle)

    def test_06_missing_candidate(self):

        handle, _ = self.stage()

        del self.coordinator._m3_candidates[
            handle.context.replay_key
        ]

        with self.assertRaisesRegex(
            RuntimeError,
            "Staged handshake ownership unresolved",
        ):
            self.cancel(handle)

        self.assert_blocked(handle, "RESERVED")

    def test_07_conflicting_ownership(self):

        handle, original = self.stage()

        self.coordinator._candidates[
            handle.context.replay_key
        ] = original

        with self.assertRaisesRegex(
            RuntimeError,
            "Staged handshake ownership unresolved",
        ):
            self.cancel(handle)

        self.assert_blocked(handle, "RESERVED")

    def test_08_durable_abort_failure(self):

        handle, _ = self.stage()

        with patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED",
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Durable abort unresolved",
            ):
                self.cancel(handle)

        self.assert_blocked(handle, "RESERVED")

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

    def test_09_post_commit_exception(self):

        handle, _ = self.stage()

        original = self.store.abort_reservation

        def abort(*args):

            self.assertEqual(
                original(*args),
                "ABORTED",
            )

            raise RuntimeError(
                "Injected post-commit failure"
            )

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=abort,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Injected post-commit failure",
            ):
                self.cancel(handle)

        self.assert_blocked(handle, "ABORTED")

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

    def test_10_no_repeated_destruction(self):

        handle, _ = self.stage()

        self.adapter.fail_destroy = True

        with patch.object(
            self.adapter,
            "destroy_ephemeral",
            side_effect=AssertionError(
                "Repeated destruction forbidden"
            ),
        ) as destroy:

            self.assertEqual(
                self.cancel(handle), "ABORTED"
            )

            destroy.assert_not_called()

        self.assert_empty(handle)


class TestWaitM4CancellationDelete(
    WaitM4CancellationRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestWaitM4CancellationWal(
    WaitM4CancellationRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
