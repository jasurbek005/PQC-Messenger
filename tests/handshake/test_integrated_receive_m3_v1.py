"""Integrated responder M3/M4 regression.

Internal staging only.
Synthetic cryptographic provider.
No installation or publication authority.
"""

import tempfile
import unittest

from pathlib import Path
from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
    OperationState,
)

from integrated_m1_v1 import build_m1
from integrated_m3_v1 import build_m3
from integrated_m4_v1 import M4Candidate

from integrated_crypto_v1 import (
    verify_m4,
    application_keys,
)

from integrated_responder_v1 import (
    ResponderCoordinator,
)

from integrated_responder_m3_admission_v1 import (
    ResponderM3AdmissionStore,
)

from test_integrated_responder_v1 import SyntheticAdapter


def mutate(data, offset):
    return (
        data[:offset]
        + bytes([data[offset] ^ 1])
        + data[offset + 1:]
    )


class ReceiveM3Regression:

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.store = ResponderM3AdmissionStore(
            Path(self.tmp.name) / "responder.db",
            self.mode,
        )

        self.adapter = SyntheticAdapter()

        self.initiator = b"I" * 1984
        self.responder = b"R" * 1984
        self.secret = bytes(range(32))
        self.now = 1000

        self.store.enroll(self.initiator)

        self.coordinator = ResponderCoordinator(
            self.store,
            self.adapter,
            self.responder,
            self.responder,
            lambda: self.now,
        )

    def stage(self, hid=b"H" * 32):
        context = ContextIdentity(
            Role.INITIATOR,
            self.initiator,
            self.responder,
            hid,
        )

        first = build_m1(
            self.adapter,
            context,
            self.initiator,
        )

        try:
            status, handle = (
                self.coordinator.receive_m1(
                    first.frame
                )
            )

            self.assertEqual(status, "M2_STAGED")

            original = self.coordinator._candidates[
                handle.context.replay_key
            ]

            status, third = build_m3(
                self.adapter,
                context,
                first.frame,
                original.frame,
                self.secret,
            )

            self.assertEqual(status, "M3_BUILT")

            return handle, original, third

        finally:
            self.adapter.destroy_ephemeral(
                first.ephemeral_handle
            )

    def assert_wait_m3(self, handle, original):
        snapshot = self.coordinator.snapshot(handle)

        self.assertIs(
            snapshot[0],
            ProtocolState.WAIT_M3,
        )

        self.assertIs(
            snapshot[1],
            OperationState.IDLE,
        )

        self.assertEqual(snapshot[4], 61000)

        key = handle.context.replay_key

        self.assertIs(
            self.coordinator._candidates[key],
            original,
        )

        self.assertNotIn(
            key,
            self.coordinator._m4_candidates,
        )

        self.assertEqual(
            self.coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.m4_staged_count(), 0
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertFalse(self.coordinator.blocked())
        self.assertTrue(self.store.integrity())

    def assert_ready(self, handle, original, third):
        snapshot = self.coordinator.snapshot(handle)

        self.assertIs(
            snapshot[0],
            ProtocolState.WAIT_M3,
        )

        self.assertIs(
            snapshot[1],
            OperationState.READY,
        )

        self.assertEqual(snapshot[4], 61000)

        key = handle.context.replay_key

        self.assertNotIn(
            key,
            self.coordinator._candidates,
        )

        ticket, candidate = (
            self.coordinator._m4_candidates[key]
        )

        self.assertIs(type(candidate), M4Candidate)
        self.assertEqual(ticket.context, handle.context)
        self.assertEqual(ticket.generation, handle.generation)
        self.assertEqual(ticket.operation, snapshot[2])
        self.assertEqual(ticket.revision, snapshot[3])
        self.assertEqual(ticket.deadline_ms, snapshot[4])

        self.assertEqual(candidate.context, handle.context)
        self.assertEqual(candidate.m1, original.m1)
        self.assertEqual(candidate.m2, original.frame)
        self.assertEqual(candidate.m3, third.frame)

        self.assertTrue(
            verify_m4(
                candidate.m1,
                candidate.m2,
                candidate.m3,
                candidate.frame,
                original.keys,
            )
        )

        self.assertEqual(
            candidate.keys,
            application_keys(
                candidate.m1,
                candidate.m2,
                candidate.m3,
                candidate.frame,
                third.keys,
            ),
        )

        self.assertEqual(
            self.coordinator.staged_count(), 1
        )

        self.assertEqual(
            self.coordinator.m4_staged_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertFalse(self.coordinator.blocked())
        self.assertTrue(self.store.integrity())

        db = self.store.connect()

        try:
            for table in (
                "intent",
                "session",
                "wrapped_keys",
                "outgoing",
                "incoming",
                "completion",
            ):
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM " + table
                    ).fetchone()[0],
                    0,
                )
        finally:
            db.close()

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
            self.coordinator.m4_staged_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assertFalse(self.coordinator.blocked())
        self.assertTrue(self.store.integrity())

    def test_01_valid_m3(self):
        handle, original, third = self.stage()

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        self.assert_ready(handle, original, third)

    def test_02_invalid_maci(self):
        handle, original, third = self.stage()

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, mutate(third.frame, 44)
            ),
            "INVALID_MACI",
        )

        self.assert_wait_m3(handle, original)

    def test_03_invalid_maci_retry(self):
        handle, original, third = self.stage()

        initial = self.coordinator.snapshot(handle)[2]

        for _ in range(10):
            self.assertEqual(
                self.coordinator.receive_m3(
                    handle, mutate(third.frame, 75)
                ),
                "INVALID_MACI",
            )

            self.assert_wait_m3(handle, original)

        self.assertEqual(
            self.coordinator.snapshot(handle)[2],
            initial + 10,
        )

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        self.assert_ready(handle, original, third)

    def test_04_malformed_m3(self):
        handle, original, third = self.stage()

        initial = self.coordinator.snapshot(handle)

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=AssertionError(
                "Malformed frame reached builder"
            ),
        ):
            for frame in (
                b"",
                third.frame[:-1],
                third.frame + b"\x00",
                bytearray(third.frame),
                None,
                mutate(third.frame, 12),
            ):
                self.assertEqual(
                    self.coordinator.receive_m3(
                        handle, frame
                    ),
                    "INVALID_FRAME",
                )

                self.assert_wait_m3(handle, original)

                self.assertEqual(
                    self.coordinator.snapshot(handle),
                    initial,
                )

    def test_05_forged_handle(self):
        handle, original, third = self.stage()

        forged = replace(handle)

        self.assertIsNot(forged, handle)

        self.assertEqual(
            self.coordinator.receive_m3(
                forged, third.frame
            ),
            "NOT_FOUND",
        )

        self.assert_wait_m3(handle, original)

    def test_06_expired_context(self):
        handle, original, third = self.stage()

        self.now = 61000

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=AssertionError(
                "Expired context reached builder"
            ),
        ):
            self.assertEqual(
                self.coordinator.receive_m3(
                    handle, third.frame
                ),
                "EXPIRED",
            )

        self.assert_aborted(handle)

    def test_07_revoked_peer(self):
        handle, original, third = self.stage()

        self.store.revoke(self.initiator)

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "UNTRUSTED",
        )

        self.assert_aborted(handle)

    def test_08_duplicate_valid_m3(self):
        handle, original, third = self.stage()

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        key = handle.context.replay_key

        staged = self.coordinator._m4_candidates[key]

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=AssertionError(
                "Duplicate reached builder"
            ),
        ):
            self.assertEqual(
                self.coordinator.receive_m3(
                    handle, third.frame
                ),
                "INVALID_STATE",
            )

        self.assertIs(
            self.coordinator._m4_candidates[key],
            staged,
        )

        self.assert_ready(handle, original, third)

    def test_09_cancel_before_m3(self):
        handle, original, third = self.stage()

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "NOT_FOUND",
        )

        self.assert_aborted(handle)

    def test_10_no_new_kem_or_signature(self):
        handle, original, third = self.stage()

        with patch.object(
            self.adapter,
            "encapsulate",
            side_effect=AssertionError("Unexpected KEM"),
        ), patch.object(
            self.adapter,
            "decapsulate",
            side_effect=AssertionError("Unexpected KEM"),
        ), patch.object(
            self.adapter,
            "sign",
            side_effect=AssertionError("Unexpected signing"),
        ), patch.object(
            self.adapter,
            "verify",
            side_effect=AssertionError("Unexpected verify"),
        ):
            self.assertEqual(
                self.coordinator.receive_m3(
                    handle, third.frame
                ),
                "M4_STAGED",
            )

        self.assert_ready(handle, original, third)


class TestReceiveM3Delete(
    ReceiveM3Regression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestReceiveM3Wal(
    ReceiveM3Regression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
