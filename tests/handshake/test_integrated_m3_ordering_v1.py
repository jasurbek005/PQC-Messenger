"""Deterministic responder receive/cancel ordering.

Synthetic cryptography and controlled thread scheduling.
"""

import unittest

from threading import Event
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from integrated_m4_v1 import build_m4

from test_integrated_receive_m3_v1 import (
    ReceiveM3Regression,
)


class M3OrderingRegression:

    setUp = ReceiveM3Regression.setUp
    stage = ReceiveM3Regression.stage
    assert_aborted = ReceiveM3Regression.assert_aborted

    def test_01_receive_first(self):

        handle, _, third = self.stage()

        entered = Event()
        release = Event()
        cancel_started = Event()
        cancel_finished = Event()

        def paused_builder(*args, **kwargs):

            entered.set()

            if not release.wait(timeout=10):
                raise RuntimeError(
                    "Builder release timeout"
                )

            return build_m4(*args, **kwargs)

        def cancel():

            cancel_started.set()

            try:
                return self.coordinator.cancel_staged(
                    handle
                )
            finally:
                cancel_finished.set()

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=paused_builder,
        ) as builder:

            with ThreadPoolExecutor(
                max_workers=2
            ) as executor:

                receive_future = executor.submit(
                    self.coordinator.receive_m3,
                    handle,
                    third.frame,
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
                        cancel_finished.wait(
                            timeout=0.1
                        )
                    )

                finally:
                    release.set()

                self.assertEqual(
                    receive_future.result(timeout=10),
                    "M4_STAGED",
                )

                self.assertEqual(
                    cancel_future.result(timeout=10),
                    "ABORTED",
                )

            self.assertEqual(
                builder.call_count, 1
            )

        self.assert_aborted(handle)

        self.assertEqual(
            self.coordinator.receive_m3(
                handle, third.frame
            ),
            "NOT_FOUND",
        )

        print(
            self.mode,
            "RECEIVE_FIRST: PASS",
        )

    def test_02_cancel_first(self):

        handle, _, third = self.stage()

        entered = Event()
        release = Event()
        receive_started = Event()
        receive_finished = Event()

        abort = self.store.abort_reservation

        def paused_abort(*args, **kwargs):

            entered.set()

            if not release.wait(timeout=10):
                raise RuntimeError(
                    "Abort release timeout"
                )

            return abort(*args, **kwargs)

        def receive():

            receive_started.set()

            try:
                return self.coordinator.receive_m3(
                    handle,
                    third.frame,
                )
            finally:
                receive_finished.set()

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=paused_abort,
        ), patch(
            "integrated_responder_v1.build_m4",
            wraps=build_m4,
        ) as builder:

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
                        receive_finished.wait(
                            timeout=0.1
                        )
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

            builder.assert_not_called()

        self.assert_aborted(handle)

        print(
            self.mode,
            "CANCEL_FIRST: PASS",
        )


class TestM3OrderingDelete(
    M3OrderingRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM3OrderingWal(
    M3OrderingRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
