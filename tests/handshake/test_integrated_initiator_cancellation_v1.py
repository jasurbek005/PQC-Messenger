"""Initiator cancellation security regression.

Synthetic provider handles.
Persistent SQLite DELETE and WAL modes.
Synchronous coordinator model only.
"""

import unittest

from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from test_integrated_initiator_ownership_v1 import (
    InitiatorOwnershipRegression,
)


class InitiatorCancellationRegression:

    setUp = InitiatorOwnershipRegression.setUp

    def stage(self):

        status, handle = self.coordinator.start(
            self.peer
        )

        self.assertEqual(status, "M1_STAGED")
        self.assertIsNotNone(handle)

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

        self.assertEqual(
            self.store.replay_state(
                handle.context
            ),
            "RESERVED",
        )

        return handle

    def cancel(self, handle):

        return self.coordinator.cancel_staged(
            handle
        )

    def assert_empty(self):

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

        self.assertTrue(
            self.store.integrity()
        )

    def assert_blocked(
        self,
        handle,
        replay_state,
        quarantine,
        live,
    ):

        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.quarantine_count(),
            quarantine,
        )

        self.assertEqual(
            len(self.adapter.live), live
        )

        self.assertEqual(
            self.store.replay_state(
                handle.context
            ),
            replay_state,
        )

        self.assertEqual(
            self.store.pending_count(),
            int(replay_state == "RESERVED"),
        )

        snapshot = self.coordinator.snapshot(
            handle
        )

        self.assertEqual(
            snapshot[1],
            OperationState.ABORT_PENDING,
        )

        self.assertEqual(
            self.coordinator.start(self.peer),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            self.cancel(handle),
            "COORDINATOR_BLOCKED",
        )

        self.assertTrue(
            self.store.integrity()
        )

    def test_01_normal_cancellation(self):

        handle = self.stage()

        self.assertEqual(
            self.cancel(handle),
            "ABORTED",
        )

        self.assertEqual(
            self.store.replay_state(
                handle.context
            ),
            "ABORTED",
        )

        self.assertIsNone(
            self.coordinator.snapshot(handle)
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assert_empty()

    def test_02_duplicate_cancellation(self):

        handle = self.stage()

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        for _ in range(10):

            self.assertEqual(
                self.cancel(handle),
                "NOT_FOUND",
            )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assert_empty()

    def test_03_forged_handle(self):

        handle = self.stage()
        forged = replace(handle)

        self.assertIsNot(forged, handle)

        self.assertEqual(
            self.cancel(forged),
            "NOT_FOUND",
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 0
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.cancel(handle), "ABORTED"
        )

        self.assert_empty()

    def test_04_expired_context(self):

        handle = self.stage()

        self.now = (
            self.coordinator.snapshot(handle)[4]
        )

        self.assertEqual(
            self.cancel(handle),
            "ABORTED",
        )

        self.assert_empty()

    def test_05_revoked_peer(self):

        handle = self.stage()

        self.store.revoke(self.peer)

        self.assertEqual(
            self.cancel(handle),
            "ABORTED",
        )

        self.assert_empty()

    def test_06_destroy_failure(self):

        handle = self.stage()

        private_handle = self.adapter.live[0]

        self.adapter.fail_destroy = True

        with self.assertRaisesRegex(
            RuntimeError,
            "Injected destruction failure",
        ):
            self.cancel(handle)

        self.assert_blocked(
            handle,
            replay_state="RESERVED",
            quarantine=1,
            live=1,
        )

        self.assertIs(
            self.coordinator._quarantine[
                handle.context.replay_key
            ],
            private_handle,
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

    def test_07_durable_abort_failure(self):

        handle = self.stage()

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

        self.assert_blocked(
            handle,
            replay_state="RESERVED",
            quarantine=0,
            live=0,
        )

        self.assertEqual(
            self.adapter.destroyed, 1
        )

    def test_08_post_commit_exception(self):

        handle = self.stage()

        original = self.store.abort_reservation

        def abort(*args):

            result = original(*args)

            self.assertEqual(
                result, "ABORTED"
            )

            raise RuntimeError(
                "Injected post-commit exception"
            )

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=abort,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Injected post-commit exception",
            ):
                self.cancel(handle)

        self.assert_blocked(
            handle,
            replay_state="ABORTED",
            quarantine=0,
            live=0,
        )

    def test_09_retirement_failure(self):

        handle = self.stage()

        with patch.object(
            self.coordinator._registry,
            "retire_aborted",
            return_value="BLOCKED",
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Registry retirement unresolved",
            ):
                self.cancel(handle)

        self.assert_blocked(
            handle,
            replay_state="ABORTED",
            quarantine=0,
            live=0,
        )

    def test_10_concurrent_cancellation(self):

        handle = self.stage()

        barrier = Barrier(8)

        def worker():

            barrier.wait(timeout=10)

            return self.cancel(handle)

        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            futures = [
                executor.submit(worker)
                for _ in range(8)
            ]

            results = [
                future.result(timeout=15)
                for future in futures
            ]

        self.assertEqual(
            results.count("ABORTED"), 1
        )

        self.assertEqual(
            results.count("NOT_FOUND"), 7
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assert_empty()

    def test_11_capacity_reuse(self):

        for number in range(100):

            with self.subTest(number=number):

                handle = self.stage()

                self.assertEqual(
                    self.cancel(handle),
                    "ABORTED",
                )

                self.assert_empty()

        self.assertEqual(
            self.adapter.generated, 100
        )

        self.assertEqual(
            self.adapter.destroyed, 100
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 100
        )

        with self.store.writer() as db:

            count = db.execute(
                """SELECT COUNT(*) FROM replay
                   WHERE state='ABORTED'"""
            ).fetchone()[0]

        self.assertEqual(count, 100)

    def test_12_cleanup_ordering(self):

        handle = self.stage()

        original = self.store.abort_reservation

        observed = []

        def abort(*args):

            self.assertEqual(
                len(self.adapter.live), 0
            )

            self.assertEqual(
                self.adapter.destroyed, 1
            )

            self.assertEqual(
                self.store.replay_state(
                    handle.context
                ),
                "RESERVED",
            )

            observed.append(
                "CLEANUP_BEFORE_ABORT"
            )

            return original(*args)

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=abort,
        ):

            self.assertEqual(
                self.cancel(handle),
                "ABORTED",
            )

        self.assertEqual(
            observed,
            ["CLEANUP_BEFORE_ABORT"],
        )

        self.assert_empty()


class TestInitiatorCancellationDelete(
    InitiatorCancellationRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestInitiatorCancellationWal(
    InitiatorCancellationRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
