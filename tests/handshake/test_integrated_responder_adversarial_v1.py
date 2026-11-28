"""Extended responder adversarial regression.

Synthetic provider and transaction fault injection.
Not production cryptographic certification.
"""

import unittest

from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from integrated_v1 import (
    ContextIdentity,
    Role,
    OperationState,
)

from integrated_responder_admission_v1 import (
    ResponderAdmissionStore,
)

from integrated_responder_v1 import (
    ResponderCoordinator,
)

from test_integrated_responder_v1 import (
    ResponderRegression,
)


class ResponderAdversarial:

    setUp = ResponderRegression.setUp
    frame = ResponderRegression.frame
    new_coordinator = ResponderRegression.new_coordinator
    assert_empty = ResponderRegression.assert_empty

    def context(self, number, peer=None):
        return ContextIdentity(
            Role.RESPONDER,
            self.responder,
            self.initiator if peer is None else peer,
            number.to_bytes(32, "big")
        )

    def assert_blocked(self, pending):
        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.pending_count(),
            pending
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.receive_m1(
                self.frame(99999)
            ),
            ("COORDINATOR_BLOCKED", None)
        )

        self.assertTrue(self.store.integrity())

    def test_08_precommit_reservation_failure(self):
        frame = self.frame(1)

        with patch.object(
            self.store,
            "reserve",
            side_effect=RuntimeError(
                "Synthetic precommit failure"
            )
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Reservation outcome uncertain"
            ):
                self.coordinator.receive_m1(frame)

        self.assert_blocked(0)

        self.assertIsNone(
            self.store.replay_state(self.context(1))
        )

        self.assertEqual(
            self.adapter.encap_calls, 0
        )

    def test_09_unknown_reservation_status(self):
        frame = self.frame(1)

        with patch.object(
            self.store,
            "reserve",
            return_value="UNKNOWN_STATUS"
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Reservation outcome uncertain"
            ):
                self.coordinator.receive_m1(frame)

        self.assert_blocked(0)

        self.assertEqual(
            self.adapter.encap_calls, 0
        )

    def test_10_durable_abort_failure(self):
        status, handle = (
            self.coordinator.receive_m1(
                self.frame(1)
            )
        )

        self.assertEqual(status, "M2_STAGED")

        with patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED"
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Durable abort unresolved"
            ):
                self.coordinator.cancel_staged(handle)

        self.assert_blocked(1)

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED"
        )

        self.assertEqual(
            self.coordinator.snapshot(handle)[1],
            OperationState.ABORT_PENDING
        )

    def test_11_postcommit_abort_failure(self):
        status, handle = (
            self.coordinator.receive_m1(
                self.frame(1)
            )
        )

        self.assertEqual(status, "M2_STAGED")

        original = self.store.abort_reservation

        def uncertain(context, revision):
            self.assertEqual(
                original(context, revision),
                "ABORTED"
            )

            raise RuntimeError(
                "Synthetic postcommit abort failure"
            )

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=uncertain
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "Synthetic postcommit abort failure"
            ):
                self.coordinator.cancel_staged(handle)

        self.assert_blocked(0)

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED"
        )

        self.assertEqual(
            self.coordinator.snapshot(handle)[1],
            OperationState.ABORT_PENDING
        )

    def test_12_revision_change_during_m2(self):
        frame = self.frame(1)
        original = self.adapter.sign
        changed = []

        def sign(handle, message, context):
            result = original(
                handle, message, context
            )

            if handle == self.responder and not changed:
                self.assertTrue(
                    self.store.revoke(self.initiator)
                )

                self.assertTrue(
                    self.store.retrust(self.initiator)
                )

                changed.append(True)

            return result

        with patch.object(
            self.adapter,
            "sign",
            side_effect=sign
        ):
            self.assertEqual(
                self.coordinator.receive_m1(frame),
                ("UNTRUSTED", None)
            )

        self.assertEqual(changed, [True])

        self.assertEqual(
            self.store.trust_snapshot(self.initiator),
            (3, 1, 0)
        )

        self.assertEqual(
            self.store.replay_state(self.context(1)),
            "ABORTED"
        )

        self.assertEqual(
            self.adapter.encap_calls, 1
        )

        self.assert_empty()

        self.assertFalse(
            self.coordinator.blocked()
        )

    def test_13_exact_deadline_boundary(self):
        original = self.adapter.encapsulate

        def encap_before(key):
            result = original(key)
            self.now += 59999
            return result

        with patch.object(
            self.adapter,
            "encapsulate",
            side_effect=encap_before
        ):
            status, handle = (
                self.coordinator.receive_m1(
                    self.frame(1)
                )
            )

        self.assertEqual(status, "M2_STAGED")

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED"
        )

        def encap_at(key):
            result = original(key)
            self.now += 60000
            return result

        with patch.object(
            self.adapter,
            "encapsulate",
            side_effect=encap_at
        ):
            self.assertEqual(
                self.coordinator.receive_m1(
                    self.frame(2)
                ),
                ("EXPIRED", None)
            )

        self.assertEqual(
            self.store.replay_state(self.context(2)),
            "ABORTED"
        )

        self.assert_empty()

    def test_14_monotonic_clock_rollback(self):
        frame = self.frame(1)
        original = self.adapter.encapsulate

        def rollback(key):
            result = original(key)
            self.now -= 1
            return result

        with patch.object(
            self.adapter,
            "encapsulate",
            side_effect=rollback
        ):
            with self.assertRaises(ValueError):
                self.coordinator.receive_m1(frame)

        self.assertEqual(
            self.store.replay_state(self.context(1)),
            "ABORTED"
        )

        self.assert_empty()

        self.assertFalse(
            self.coordinator.blocked()
        )

    def test_15_cross_coordinator_capacity(self):
        other_store = ResponderAdmissionStore(
            self.store.path,
            self.mode
        )

        other = ResponderCoordinator(
            other_store,
            self.adapter,
            self.responder,
            self.responder,
            lambda: self.now
        )

        owned = []

        for number in range(63):
            peer = (
                number + 100
            ).to_bytes(1984, "big")

            self.assertTrue(
                self.store.enroll(peer)
            )

            coordinator = (
                self.coordinator
                if number % 2 == 0
                else other
            )

            status, handle = coordinator.receive_m1(
                self.frame(number, peer)
            )

            self.assertEqual(status, "M2_STAGED")
            owned.append((coordinator, handle))

        peers = [
            (1000 + n).to_bytes(1984, "big")
            for n in range(2)
        ]

        for peer in peers:
            self.assertTrue(self.store.enroll(peer))

        frames = [
            self.frame(1000 + n, peer)
            for n, peer in enumerate(peers)
        ]

        coordinators = [self.coordinator, other]

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    coordinator.receive_m1,
                    frame
                )
                for coordinator, frame in zip(
                    coordinators, frames
                )
            ]

            results = [
                future.result(timeout=15)
                for future in futures
            ]

        statuses = [
            status for status, _ in results
        ]

        self.assertCountEqual(
            statuses,
            ["M2_STAGED", "GLOBAL_LIMIT"]
        )

        self.assertEqual(
            self.store.pending_count(), 64
        )

        self.assertEqual(
            other_store.pending_count(), 64
        )

        for coordinator, result in zip(
            coordinators, results
        ):
            status, handle = result

            if status == "M2_STAGED":
                owned.append((coordinator, handle))

        self.assertEqual(
            self.adapter.encap_calls, 64
        )

        for coordinator, handle in owned:
            self.assertEqual(
                coordinator.cancel_staged(handle),
                "ABORTED"
            )

        self.assert_empty()

        self.assertEqual(other.registry_count(), 0)
        self.assertEqual(other.staged_count(), 0)
        self.assertTrue(other_store.integrity())

    def test_16_database_reopening_replay(self):
        frame = self.frame(1)

        status, handle = (
            self.coordinator.receive_m1(frame)
        )

        self.assertEqual(status, "M2_STAGED")

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED"
        )

        path = self.store.path

        self.store = ResponderAdmissionStore(
            path,
            self.mode
        )

        self.coordinator = self.new_coordinator()

        self.assertEqual(
            self.store.replay_state(self.context(1)),
            "ABORTED"
        )

        self.assertEqual(
            self.coordinator.receive_m1(frame),
            ("DUPLICATE", None)
        )

        self.assertEqual(
            self.adapter.encap_calls, 1
        )

        self.assert_empty()

    def test_17_invalid_kem_output_cleanup(self):
        invalid_outputs = [
            (b"C" * 1119, bytes(32)),
            (b"C" * 1121, bytes(32)),
            (b"C" * 1120, bytes(31)),
            (b"C" * 1120, bytes(33)),
            (bytearray(1120), bytes(32)),
            (b"C" * 1120, bytearray(32)),
        ]

        for number, output in enumerate(
            invalid_outputs, start=1
        ):
            with self.subTest(number=number):
                frame = self.frame(number)

                with patch.object(
                    self.adapter,
                    "encapsulate",
                    return_value=output
                ):
                    with self.assertRaises(ValueError):
                        self.coordinator.receive_m1(frame)

                self.assertEqual(
                    self.store.replay_state(
                        self.context(number)
                    ),
                    "ABORTED"
                )

                self.assert_empty()

                self.assertFalse(
                    self.coordinator.blocked()
                )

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


class TestAdversarialDelete(
    ResponderAdversarial,
    unittest.TestCase
):
    mode = "DELETE"


class TestAdversarialWal(
    ResponderAdversarial,
    unittest.TestCase
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
