"""Concurrent responder M3/M4 regression.

Synthetic cryptography and thread-level contention.
"""

import unittest

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from integrated_m4_v1 import build_m4

from test_integrated_receive_m3_v1 import (
    ReceiveM3Regression,
)


class M3ConcurrencyRegression:

    setUp = ReceiveM3Regression.setUp
    stage = ReceiveM3Regression.stage

    assert_ready = ReceiveM3Regression.assert_ready
    assert_aborted = ReceiveM3Regression.assert_aborted

    @staticmethod
    def invalid_maci(frame):
        return frame[:-1] + bytes(
            [frame[-1] ^ 1]
        )

    def parallel(self, jobs):

        barrier = Barrier(len(jobs))

        def execute(job):
            barrier.wait(timeout=10)
            return job()

        with ThreadPoolExecutor(
            max_workers=len(jobs)
        ) as executor:

            futures = [
                executor.submit(execute, job)
                for job in jobs
            ]

            return [
                future.result(timeout=20)
                for future in futures
            ]

    def cancel(self, handle):

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "ABORTED",
        )

        self.assert_aborted(handle)

    def test_01_concurrent_valid_m3(self):

        handle, original, third = self.stage()

        with patch(
            "integrated_responder_v1.build_m4",
            wraps=build_m4,
        ) as builder:

            results = self.parallel([
                lambda: self.coordinator.receive_m3(
                    handle, third.frame
                )
                for _ in range(8)
            ])

            self.assertEqual(
                Counter(results),
                Counter({
                    "M4_STAGED": 1,
                    "INVALID_STATE": 7,
                }),
            )

            self.assertEqual(
                builder.call_count, 1
            )

        self.assert_ready(
            handle, original, third
        )

        self.cancel(handle)

    def test_02_concurrent_invalid_maci(self):

        handle, original, third = self.stage()

        invalid = self.invalid_maci(
            third.frame
        )

        results = self.parallel([
            lambda: self.coordinator.receive_m3(
                handle, invalid
            )
            for _ in range(8)
        ])

        self.assertEqual(
            Counter(results),
            Counter({"INVALID_MACI": 8}),
        )

        key = handle.context.replay_key

        self.assertIs(
            self.coordinator._candidates[key],
            original,
        )

        self.assertEqual(
            self.coordinator.m4_staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "M4_STAGED",
        )

        self.assert_ready(
            handle, original, third
        )

        self.cancel(handle)

    def test_03_mixed_valid_invalid(self):

        handle, original, third = self.stage()

        invalid = self.invalid_maci(
            third.frame
        )

        frames = (
            [third.frame] * 4
            + [invalid] * 4
        )

        results = self.parallel([
            lambda frame=frame:
                self.coordinator.receive_m3(
                    handle, frame
                )
            for frame in frames
        ])

        counts = Counter(results)

        self.assertEqual(
            counts["M4_STAGED"], 1
        )

        self.assertEqual(
            counts["INVALID_STATE"]
            + counts["INVALID_MACI"],
            7,
        )

        self.assertLessEqual(
            counts["INVALID_MACI"], 4
        )

        self.assert_ready(
            handle, original, third
        )

        self.cancel(handle)

    def test_04_cross_context_frames(self):

        h1, o1, t1 = self.stage(b"A" * 32)
        h2, o2, t2 = self.stage(b"B" * 32)

        results = self.parallel([
            lambda: self.coordinator.receive_m3(
                h1, t2.frame
            ),
            lambda: self.coordinator.receive_m3(
                h2, t1.frame
            ),
        ])

        self.assertEqual(
            results,
            ["INVALID_FRAME", "INVALID_FRAME"],
        )

        self.assertIs(
            self.coordinator._candidates[
                h1.context.replay_key
            ],
            o1,
        )

        self.assertIs(
            self.coordinator._candidates[
                h2.context.replay_key
            ],
            o2,
        )

        self.assertEqual(
            self.coordinator.m4_staged_count(), 0
        )

        results = self.parallel([
            lambda: self.coordinator.receive_m3(
                h1, t1.frame
            ),
            lambda: self.coordinator.receive_m3(
                h2, t2.frame
            ),
        ])

        self.assertEqual(
            results,
            ["M4_STAGED", "M4_STAGED"],
        )

        self.assertEqual(
            self.coordinator.m4_staged_count(), 2
        )

        for handle in (h1, h2):
            self.assertEqual(
                self.coordinator.cancel_staged(
                    handle
                ),
                "ABORTED",
            )

        self.assert_aborted(h1)
        self.assert_aborted(h2)

    def test_05_receive_cancel_race(self):

        outcomes = Counter()

        for number in range(1, 31):

            handle, _, third = self.stage(
                number.to_bytes(32, "big")
            )

            receive, cancel = self.parallel([
                lambda: self.coordinator.receive_m3(
                    handle, third.frame
                ),
                lambda: self.coordinator.cancel_staged(
                    handle
                ),
            ])

            self.assertIn(
                receive,
                ("M4_STAGED", "NOT_FOUND"),
            )

            self.assertEqual(cancel, "ABORTED")

            outcomes[receive] += 1

            self.assert_aborted(handle)

        print(
            "M3 receive/cancel outcomes:",
            self.mode,
            dict(outcomes),
        )

    def test_06_repeated_parallel_lifecycle(self):

        for number in range(1, 101):

            handle, original, third = self.stage(
                number.to_bytes(32, "big")
            )

            invalid = self.invalid_maci(
                third.frame
            )

            results = self.parallel([
                lambda: self.coordinator.receive_m3(
                    handle, invalid
                ),
                lambda: self.coordinator.receive_m3(
                    handle, third.frame
                ),
            ])

            self.assertIn(
                results[0],
                ("INVALID_MACI", "INVALID_STATE"),
            )

            self.assertEqual(
                results[1],
                "M4_STAGED",
            )

            self.assert_ready(
                handle, original, third
            )

            self.cancel(handle)

        self.assertEqual(
            self.adapter.encap_calls, 100
        )

        self.assertTrue(
            self.store.integrity()
        )


class TestM3ConcurrencyDelete(
    M3ConcurrencyRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM3ConcurrencyWal(
    M3ConcurrencyRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
