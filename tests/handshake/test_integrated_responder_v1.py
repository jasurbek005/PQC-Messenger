"""Persistent responder regression tests.

Synthetic cryptography only.
No production security certification.
"""

import hashlib
import tempfile
import unittest

from dataclasses import replace
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from integrated_v1 import (
    ContextIdentity,
    Role,
    ProtocolState,
)

from integrated_crypto_v1 import CryptoAdapter
from integrated_m1_v1 import build_m1

from integrated_responder_admission_v1 import (
    ResponderAdmissionStore,
)

from integrated_responder_v1 import (
    ResponderCoordinator,
)


class SyntheticAdapter(CryptoAdapter):

    def __init__(self):
        self.encap_calls = 0
        self.fail_encap = False

    def generate_ephemeral(self):
        return b"E" * 1216, object()

    def validate_kem_public(self, key):
        return key == b"E" * 1216

    def encapsulate(self, key):
        assert key == b"E" * 1216

        self.encap_calls += 1

        if self.fail_encap:
            raise RuntimeError("Synthetic KEM failure")

        return b"C" * 1120, bytes(range(32))

    def decapsulate(self, handle, ciphertext):
        raise AssertionError("Unexpected decapsulation")

    def sign(self, handle, message, context):
        return hashlib.shake_256(
            handle + context + message
        ).digest(3373)

    def verify(self, key, message, signature, context):
        return signature == self.sign(
            key, message, context
        )

    def destroy_ephemeral(self, handle):
        pass


class ResponderRegression:

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.store = ResponderAdmissionStore(
            Path(self.tmp.name) / "responder.db",
            self.mode
        )

        self.adapter = SyntheticAdapter()
        self.initiator = b"I" * 1984
        self.responder = b"R" * 1984
        self.now = 1000

        self.assertTrue(
            self.store.enroll(self.initiator)
        )

        self.coordinator = self.new_coordinator()

    def new_coordinator(self):
        return ResponderCoordinator(
            self.store,
            self.adapter,
            self.responder,
            self.responder,
            lambda: self.now
        )

    def frame(self, number, peer=None):
        if peer is None:
            peer = self.initiator

        context = ContextIdentity(
            Role.INITIATOR,
            peer,
            self.responder,
            number.to_bytes(32, "big")
        )

        candidate = build_m1(
            self.adapter,
            context,
            peer
        )

        try:
            return candidate.frame
        finally:
            self.adapter.destroy_ephemeral(
                candidate.ephemeral_handle
            )

    def assert_empty(self):
        self.assertEqual(
            self.coordinator.registry_count(), 0
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assertTrue(self.store.integrity())

    def test_01_concurrent_duplicate(self):
        frame = self.frame(1)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(
                    lambda _: self.coordinator.receive_m1(
                        frame
                    ),
                    range(8)
                )
            )

        statuses = [
            status for status, _ in results
        ]

        self.assertEqual(
            statuses.count("M2_STAGED"), 1
        )

        self.assertEqual(
            statuses.count("DUPLICATE"), 7
        )

        self.assertEqual(
            self.adapter.encap_calls, 1
        )

        handle = next(
            handle for status, handle in results
            if status == "M2_STAGED"
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED"
        )

        self.assert_empty()

    def test_02_peer_capacity(self):
        handles = []

        for number in (1, 2):
            status, handle = (
                self.coordinator.receive_m1(
                    self.frame(number)
                )
            )

            self.assertEqual(status, "M2_STAGED")
            handles.append(handle)

        self.assertEqual(
            self.coordinator.receive_m1(
                self.frame(3)
            ),
            ("PEER_LIMIT", None)
        )

        self.assertEqual(
            self.adapter.encap_calls, 2
        )

        for handle in handles:
            self.assertEqual(
                self.coordinator.cancel_staged(handle),
                "ABORTED"
            )

        self.assert_empty()

    def test_03_global_capacity(self):
        handles = []

        for number in range(64):
            peer = (
                number + 100
            ).to_bytes(1984, "big")

            self.assertTrue(
                self.store.enroll(peer)
            )

            status, handle = (
                self.coordinator.receive_m1(
                    self.frame(number, peer)
                )
            )

            self.assertEqual(status, "M2_STAGED")
            handles.append(handle)

        self.assertEqual(
            self.store.pending_count(), 64
        )

        peer = (999).to_bytes(1984, "big")

        self.assertTrue(
            self.store.enroll(peer)
        )

        overflow = self.frame(1000, peer)

        self.assertEqual(
            self.coordinator.receive_m1(overflow),
            ("GLOBAL_LIMIT", None)
        )

        self.assertEqual(
            self.adapter.encap_calls, 64
        )

        self.assertEqual(
            self.coordinator.cancel_staged(
                handles.pop()
            ),
            "ABORTED"
        )

        status, handle = (
            self.coordinator.receive_m1(overflow)
        )

        self.assertEqual(status, "M2_STAGED")
        handles.append(handle)

        self.assertEqual(
            self.adapter.encap_calls, 65
        )

        for handle in handles:
            self.assertEqual(
                self.coordinator.cancel_staged(handle),
                "ABORTED"
            )

        self.assert_empty()

    def test_04_failure_capacity_reuse(self):
        self.adapter.fail_encap = True

        for number in range(100):
            frame = self.frame(number)

            with self.assertRaisesRegex(
                RuntimeError,
                "Synthetic KEM failure"
            ):
                self.coordinator.receive_m1(frame)

            self.assert_empty()

            self.assertFalse(
                self.coordinator.blocked()
            )

        self.assertEqual(
            self.adapter.encap_calls, 100
        )

        self.adapter.fail_encap = False

        status, handle = (
            self.coordinator.receive_m1(
                self.frame(100)
            )
        )

        self.assertEqual(status, "M2_STAGED")

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED"
        )

        self.assert_empty()

    def test_05_forged_and_stale_handle(self):
        status, handle = (
            self.coordinator.receive_m1(
                self.frame(1)
            )
        )

        self.assertEqual(status, "M2_STAGED")

        forged = replace(handle)

        self.assertIsNone(
            self.coordinator.snapshot(forged)
        )

        self.assertEqual(
            self.coordinator.cancel_staged(forged),
            "NOT_FOUND"
        )

        self.assertEqual(
            self.coordinator.snapshot(handle)[0],
            ProtocolState.WAIT_M3
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED"
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "NOT_FOUND"
        )

        self.assert_empty()

    def test_06_replay_after_coordinator_restart(self):
        frame = self.frame(1)

        status, handle = (
            self.coordinator.receive_m1(frame)
        )

        self.assertEqual(status, "M2_STAGED")

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED"
        )

        self.coordinator = self.new_coordinator()

        self.assertEqual(
            self.coordinator.receive_m1(frame),
            ("DUPLICATE", None)
        )

        self.assertEqual(
            self.adapter.encap_calls, 1
        )

        self.assert_empty()

    def test_07_uncertain_reservation(self):
        frame = self.frame(1)
        original = self.store.reserve

        def uncertain(context, revision):
            result = original(context, revision)

            self.assertEqual(result, "RESERVED")

            raise RuntimeError(
                "Synthetic post-commit failure"
            )

        self.store.reserve = uncertain

        with self.assertRaises(RuntimeError):
            self.coordinator.receive_m1(frame)

        self.store.reserve = original

        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.adapter.encap_calls, 0
        )

        self.assertEqual(
            self.coordinator.receive_m1(
                self.frame(2)
            ),
            ("COORDINATOR_BLOCKED", None)
        )

        self.assertTrue(self.store.integrity())


class TestResponderDelete(
    ResponderRegression,
    unittest.TestCase
):
    mode = "DELETE"


class TestResponderWal(
    ResponderRegression,
    unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
