"""Deterministic synchronous coordinator ordering tests.

These tests exercise both serialized operation orders.
They do not establish asynchronous worker safety.
"""

import unittest

from threading import Event
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from test_integrated_receive_m2_v1 import (
    IntegratedM2Regression,
)


class M2OrderingRegression:

    setUp = IntegratedM2Regression.setUp
    stage = IntegratedM2Regression.stage
    receive = IntegratedM2Regression.receive
    assert_aborted = IntegratedM2Regression.assert_aborted

    def test_01_receive_first(self):

        handle, _, frame = self.stage()

        entered = Event()
        release = Event()
        cancel_started = Event()

        def decap_hook():

            entered.set()

            if not release.wait(timeout=10):
                raise TimeoutError(
                    "Decapsulation release timeout"
                )

        self.adapter.decap_hook = decap_hook

        def cancel():

            cancel_started.set()

            return self.coordinator.cancel_staged(
                handle
            )

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            receive_future = executor.submit(
                self.receive,
                handle,
                frame,
            )

            try:

                self.assertTrue(
                    entered.wait(timeout=5)
                )

                cancel_future = executor.submit(
                    cancel
                )

                self.assertTrue(
                    cancel_started.wait(timeout=5)
                )

                self.assertFalse(
                    cancel_future.done()
                )

            finally:

                release.set()

            self.assertEqual(
                receive_future.result(timeout=10),
                "M3_STAGED",
            )

            self.assertEqual(
                cancel_future.result(timeout=10),
                "ABORTED",
            )

        self.assertEqual(
            self.adapter.decap_calls, 1
        )

        self.assert_aborted(handle)

    def test_02_cancel_first(self):

        handle, _, frame = self.stage()

        entered = Event()
        release = Event()
        receive_started = Event()

        destroy = self.adapter.destroy_ephemeral

        def paused_destroy(private_handle):

            entered.set()

            if not release.wait(timeout=10):
                raise TimeoutError(
                    "Destruction release timeout"
                )

            destroy(private_handle)

        def receive():

            receive_started.set()

            return self.receive(handle, frame)

        with patch.object(
            self.adapter,
            "destroy_ephemeral",
            side_effect=paused_destroy,
        ):

            with ThreadPoolExecutor(
                max_workers=2
            ) as executor:

                cancel_future = executor.submit(
                    self.coordinator.cancel_staged,
                    handle,
                )

                try:

                    self.assertTrue(
                        entered.wait(timeout=5)
                    )

                    receive_future = executor.submit(
                        receive
                    )

                    self.assertTrue(
                        receive_started.wait(timeout=5)
                    )

                    self.assertFalse(
                        receive_future.done()
                    )

                finally:

                    release.set()

                self.assertEqual(
                    cancel_future.result(timeout=10),
                    "ABORTED",
                )

                self.assertEqual(
                    receive_future.result(timeout=10),
                    "NOT_FOUND",
                )

        self.assertEqual(
            self.adapter.decap_calls, 0
        )

        self.assert_aborted(handle)


class TestM2OrderingDelete(
    M2OrderingRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM2OrderingWal(
    M2OrderingRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
