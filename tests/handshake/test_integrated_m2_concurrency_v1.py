"""Synchronous initiator concurrency regression.

Tests serialized coordinator entry points.
Does not establish asynchronous worker safety.
"""

import unittest

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from test_integrated_receive_m2_v1 import (
    IntegratedM2Regression,
    mutate,
)


class M2ConcurrencyRegression:

    setUp = IntegratedM2Regression.setUp
    stage = IntegratedM2Regression.stage
    receive = IntegratedM2Regression.receive

    assert_wait_m2 = (
        IntegratedM2Regression.assert_wait_m2
    )

    assert_wait_m4 = (
        IntegratedM2Regression.assert_wait_m4
    )

    assert_aborted = (
        IntegratedM2Regression.assert_aborted
    )

    def parallel(self, actions):

        barrier = Barrier(len(actions))

        def run(action):

            barrier.wait(timeout=10)

            return action()

        with ThreadPoolExecutor(
            max_workers=len(actions)
        ) as executor:

            futures = [
                executor.submit(run, action)
                for action in actions
            ]

            return [
                future.result(timeout=15)
                for future in futures
            ]

    def assert_no_live_contexts(self):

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
            len(self.adapter.live), 0
        )

        self.assertEqual(
            self.adapter.generated,
            self.adapter.destroyed,
        )

        self.assertFalse(
            self.coordinator.blocked()
        )

        self.assertTrue(self.store.integrity())

    def test_01_parallel_valid_m2(self):

        handle, _, frame = self.stage()

        deadline = (
            self.coordinator.snapshot(handle)[4]
        )

        outcomes = self.parallel([
            lambda: self.receive(handle, frame)
            for _ in range(8)
        ])

        self.assertEqual(
            Counter(outcomes),
            {
                "M3_STAGED": 1,
                "INVALID_STATE": 7,
            },
        )

        self.assertEqual(
            self.adapter.decap_calls, 1
        )

        self.assert_wait_m4(
            handle, frame, deadline
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_02_parallel_invalid_macr(self):

        handle, original, frame = self.stage()

        deadline = (
            self.coordinator.snapshot(handle)[4]
        )

        invalid = mutate(frame, 4569)

        outcomes = self.parallel([
            lambda: self.receive(handle, invalid)
            for _ in range(8)
        ])

        self.assertEqual(
            Counter(outcomes),
            {"INVALID_MACR": 8},
        )

        self.assertEqual(
            self.adapter.decap_calls, 8
        )

        self.assert_wait_m2(
            handle, original, deadline
        )

        for private in self.adapter.decap_handles:

            self.assertIs(
                private,
                original.ephemeral_handle,
            )

        self.assertEqual(
            self.receive(handle, frame),
            "M3_STAGED",
        )

        self.assertEqual(
            self.adapter.decap_calls, 9
        )

        self.assert_wait_m4(
            handle, frame, deadline
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_03_parallel_invalid_signatures(self):

        handle, original, frame = self.stage()

        deadline = (
            self.coordinator.snapshot(handle)[4]
        )

        invalid = mutate(frame, 1196)

        outcomes = self.parallel([
            lambda: self.receive(handle, invalid)
            for _ in range(8)
        ])

        self.assertEqual(
            Counter(outcomes),
            {"AUTHENTICATION_FAILED": 8},
        )

        self.assertEqual(
            self.adapter.decap_calls, 0
        )

        self.assert_wait_m2(
            handle, original, deadline
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_04_cross_context_isolation(self):

        first, first_original, first_frame = (
            self.stage()
        )

        second, second_original, second_frame = (
            self.stage()
        )

        self.assertNotEqual(
            first.context.handshake_id,
            second.context.handshake_id,
        )

        self.assertEqual(
            self.receive(first, second_frame),
            "INVALID_FRAME",
        )

        self.assertEqual(
            self.receive(second, first_frame),
            "INVALID_FRAME",
        )

        self.assertEqual(
            self.adapter.decap_calls, 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 0
        )

        self.assertEqual(
            self.store.pending_count(), 2
        )

        for handle, original in (
            (first, first_original),
            (second, second_original),
        ):

            self.assertIs(
                self.coordinator._candidates[
                    handle.context.replay_key
                ],
                original,
            )

            snapshot = (
                self.coordinator.snapshot(handle)
            )

            self.assertEqual(
                snapshot[0],
                ProtocolState.WAIT_M2,
            )

            self.assertEqual(
                snapshot[1],
                OperationState.IDLE,
            )

        self.assertEqual(
            self.receive(first, first_frame),
            "M3_STAGED",
        )

        self.assertEqual(
            self.receive(second, second_frame),
            "M3_STAGED",
        )

        self.assertEqual(
            self.adapter.decap_calls, 2
        )

        self.assertIs(
            self.adapter.decap_handles[0],
            first_original.ephemeral_handle,
        )

        self.assertIs(
            self.adapter.decap_handles[1],
            second_original.ephemeral_handle,
        )

        self.assertEqual(
            self.coordinator.m3_staged_count(), 2
        )

        for handle in (first, second):

            self.assertEqual(
                self.coordinator.cancel_staged(
                    handle
                ),
                "ABORTED",
            )

            self.assertEqual(
                self.store.replay_state(
                    handle.context
                ),
                "ABORTED",
            )

        self.assert_no_live_contexts()

    def test_05_concurrent_receive_cancel(self):

        outcomes = Counter()

        for _ in range(30):

            handle, _, frame = self.stage()

            previous = self.adapter.decap_calls

            received, cancelled = self.parallel([
                lambda: self.receive(handle, frame),
                lambda: (
                    self.coordinator.cancel_staged(
                        handle
                    )
                ),
            ])

            self.assertEqual(
                cancelled, "ABORTED"
            )

            self.assertIn(
                received,
                ("M3_STAGED", "NOT_FOUND"),
            )

            self.assertEqual(
                self.adapter.decap_calls - previous,
                int(received == "M3_STAGED"),
            )

            outcomes[received] += 1

            self.assertEqual(
                self.store.replay_state(
                    handle.context
                ),
                "ABORTED",
            )

            self.assertIsNone(
                self.coordinator.snapshot(handle)
            )

            self.assert_no_live_contexts()

        print(
            "Receive/cancel outcomes:",
            self.mode,
            dict(outcomes),
        )

    def test_06_repeated_lifecycle(self):

        contexts = set()

        for _ in range(100):

            handle, _, frame = self.stage()

            key = handle.context.replay_key

            self.assertNotIn(key, contexts)

            contexts.add(key)

            self.assertEqual(
                self.receive(
                    handle, mutate(frame, 4569)
                ),
                "INVALID_MACR",
            )

            self.assertEqual(
                self.receive(handle, frame),
                "M3_STAGED",
            )

            self.assertEqual(
                self.coordinator.cancel_staged(
                    handle
                ),
                "ABORTED",
            )

            self.assertEqual(
                self.store.replay_state(
                    handle.context
                ),
                "ABORTED",
            )

            self.assert_no_live_contexts()

        self.assertEqual(len(contexts), 100)

        self.assertEqual(
            self.adapter.generated, 100
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 100
        )

        self.assertEqual(
            self.adapter.destroyed, 100
        )

        self.assertEqual(
            self.adapter.decap_calls, 200
        )


class TestM2ConcurrencyDelete(
    M2ConcurrencyRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM2ConcurrencyWal(
    M2ConcurrencyRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
