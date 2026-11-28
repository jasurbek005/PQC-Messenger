"""Integrated initiator M2/M3 functional regression.

Synthetic cryptography and persistent SQLite storage.
No network publication or session activation.
"""

import unittest
import tempfile

from pathlib import Path
from dataclasses import replace

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
    OperationState,
)

from integrated_initiator_v1 import (
    InitiatorCoordinator,
)

from integrated_initiator_admission_v1 import (
    InitiatorAdmissionStore,
)

from integrated_m2_v1 import build_m2

from test_integrated_initiator_ownership_v1 import (
    OwnershipAdapter,
)


def mutate(frame, offset):

    data = bytearray(frame)
    data[offset] ^= 1

    return bytes(data)


class RetryAdapter(OwnershipAdapter):

    def __init__(self):

        super().__init__()

        self.decap_calls = 0
        self.decap_handles = []
        self.decap_hook = None
        self.fail_decap = False

    def decapsulate(self, private_handle, ciphertext):

        self.decap_calls += 1

        if not any(
            item is private_handle
            for item in self.live
        ):
            raise AssertionError(
                "Decapsulation without live ownership"
            )

        self.decap_handles.append(private_handle)

        if ciphertext != b"C" * 1120:
            raise AssertionError(
                "Unexpected synthetic ciphertext"
            )

        if self.decap_hook is not None:
            self.decap_hook()

        if self.fail_decap:
            raise RuntimeError(
                "Injected decapsulation failure"
            )

        return bytes(range(32))


class IntegratedM2Regression:

    def setUp(self):

        directory = tempfile.TemporaryDirectory()

        self.addCleanup(directory.cleanup)

        self.store = InitiatorAdmissionStore(
            Path(directory.name) / "handshake.db",
            self.mode,
        )

        self.adapter = RetryAdapter()

        self.local = b"I" * 1984
        self.peer = b"R" * 1984
        self.now = 1000

        self.store.enroll(self.peer)

        self.coordinator = InitiatorCoordinator(
            self.store,
            self.adapter,
            self.local,
            self.local,
            lambda: self.now,
        )

    def stage(self):

        status, handle = self.coordinator.start(
            self.peer
        )

        self.assertEqual(status, "M1_STAGED")

        context = handle.context

        original = self.coordinator._candidates[
            context.replay_key
        ]

        responder = ContextIdentity(
            Role.RESPONDER,
            self.peer,
            self.local,
            context.handshake_id,
        )

        second = build_m2(
            self.adapter,
            responder,
            self.peer,
            original.frame,
            b"C" * 1120,
            bytes(range(32)),
        )

        return handle, original, second.frame

    def receive(self, handle, frame):

        return self.coordinator.receive_m2(
            handle, frame
        )

    def assert_wait_m2(
        self, handle, original, deadline
    ):

        snapshot = self.coordinator.snapshot(
            handle
        )

        self.assertEqual(
            snapshot[0],
            ProtocolState.WAIT_M2,
        )

        self.assertEqual(
            snapshot[1],
            OperationState.IDLE,
        )

        self.assertEqual(snapshot[4], deadline)

        self.assertIs(
            self.coordinator._candidates[
                handle.context.replay_key
            ],
            original,
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 0
        )

        self.assertEqual(len(self.adapter.live), 1)

        self.assertIs(
            self.adapter.live[0],
            original.ephemeral_handle,
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertTrue(self.store.integrity())

    def assert_wait_m4(
        self, handle, frame, deadline
    ):

        snapshot = self.coordinator.snapshot(
            handle
        )

        self.assertEqual(
            snapshot[0],
            ProtocolState.WAIT_M4,
        )

        self.assertEqual(
            snapshot[1],
            OperationState.IDLE,
        )

        self.assertEqual(snapshot[4], deadline)

        key = handle.context.replay_key

        self.assertNotIn(
            key, self.coordinator._candidates
        )

        candidate = (
            self.coordinator._m3_candidates[key]
        )

        self.assertEqual(candidate.m2, frame)

        self.assertEqual(
            candidate.context, handle.context
        )

        self.assertEqual(len(candidate.frame), 76)

        self.assertEqual(
            self.coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(self.adapter.destroyed, 1)

        self.assertEqual(len(self.adapter.live), 0)

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertTrue(self.store.integrity())

    def assert_aborted(self, handle):

        self.assertIsNone(
            self.coordinator.snapshot(handle)
        )

        self.assertEqual(
            self.coordinator.registry_count(), 0
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.quarantine_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(len(self.adapter.live), 0)

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertTrue(self.store.integrity())

    def test_01_successful_m2(self):

        handle, original, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        self.assertEqual(
            self.receive(handle, frame),
            "M3_STAGED",
        )

        self.assertEqual(self.adapter.decap_calls, 1)

        self.assertIs(
            self.adapter.decap_handles[0],
            original.ephemeral_handle,
        )

        self.assert_wait_m4(
            handle, frame, deadline
        )

    def test_02_invalid_signature(self):

        handle, original, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        self.assertEqual(
            self.receive(
                handle, mutate(frame, 1196)
            ),
            "AUTHENTICATION_FAILED",
        )

        self.assertEqual(self.adapter.decap_calls, 0)

        self.assert_wait_m2(
            handle, original, deadline
        )

    def test_03_invalid_macr(self):

        handle, original, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        self.assertEqual(
            self.receive(
                handle, mutate(frame, 4569)
            ),
            "INVALID_MACR",
        )

        self.assertEqual(self.adapter.decap_calls, 1)

        self.assert_wait_m2(
            handle, original, deadline
        )

    def test_04_retry_after_invalid_macr(self):

        handle, original, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        for _ in range(10):

            self.assertEqual(
                self.receive(
                    handle, mutate(frame, 4569)
                ),
                "INVALID_MACR",
            )

            self.assert_wait_m2(
                handle, original, deadline
            )

        self.assertEqual(
            self.receive(handle, frame),
            "M3_STAGED",
        )

        self.assertEqual(
            self.adapter.decap_calls, 11
        )

        self.assertEqual(self.adapter.generated, 1)

        for private_handle in self.adapter.decap_handles:

            self.assertIs(
                private_handle,
                original.ephemeral_handle,
            )

        self.assert_wait_m4(
            handle, frame, deadline
        )

    def test_05_malformed_m2(self):

        handle, original, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        for malformed in (
            b"",
            frame[:-1],
            frame + b"\x00",
            mutate(frame, 12),
        ):

            self.assertEqual(
                self.receive(handle, malformed),
                "INVALID_FRAME",
            )

            self.assert_wait_m2(
                handle, original, deadline
            )

        self.assertEqual(self.adapter.decap_calls, 0)

    def test_06_forged_handle(self):

        handle, original, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        self.assertEqual(
            self.receive(replace(handle), frame),
            "NOT_FOUND",
        )

        self.assertEqual(self.adapter.decap_calls, 0)

        self.assert_wait_m2(
            handle, original, deadline
        )

    def test_07_expired_deadline(self):

        handle, _, frame = self.stage()

        self.now = self.coordinator.snapshot(
            handle
        )[4]

        self.assertEqual(
            self.receive(handle, frame),
            "EXPIRED",
        )

        self.assertEqual(self.adapter.decap_calls, 0)

        self.assert_aborted(handle)

    def test_08_revoked_trust(self):

        handle, _, frame = self.stage()

        self.store.revoke(self.peer)

        self.assertEqual(
            self.receive(handle, frame),
            "UNTRUSTED",
        )

        self.assertEqual(self.adapter.decap_calls, 0)

        self.assert_aborted(handle)

    def test_09_duplicate_m2(self):

        handle, _, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        self.assertEqual(
            self.receive(handle, frame),
            "M3_STAGED",
        )

        key = handle.context.replay_key

        candidate = (
            self.coordinator._m3_candidates[key]
        )

        for _ in range(10):

            self.assertEqual(
                self.receive(handle, frame),
                "INVALID_STATE",
            )

        self.assertIs(
            self.coordinator._m3_candidates[key],
            candidate,
        )

        self.assertEqual(self.adapter.decap_calls, 1)

        self.assert_wait_m4(
            handle, frame, deadline
        )

    def test_10_integrated_cancellation(self):

        handle, _, frame = self.stage()

        self.assertEqual(
            self.receive(handle, frame),
            "M3_STAGED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assertEqual(self.adapter.decap_calls, 1)

        self.assert_aborted(handle)


class TestIntegratedM2Delete(
    IntegratedM2Regression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestIntegratedM2Wal(
    IntegratedM2Regression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
