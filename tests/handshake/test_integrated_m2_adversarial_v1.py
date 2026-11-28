"""Integrated M2 adversarial regression.

Synthetic provider fault injection.
Persistent SQLite DELETE and WAL modes.
"""

import unittest

from unittest.mock import patch

from test_integrated_receive_m2_v1 import (
    IntegratedM2Regression,
)


class M2AdversarialRegression:

    setUp = IntegratedM2Regression.setUp
    stage = IntegratedM2Regression.stage
    receive = IntegratedM2Regression.receive
    assert_aborted = IntegratedM2Regression.assert_aborted

    def assert_blocked(
        self,
        handle,
        replay,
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
            self.coordinator.m3_staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.quarantine_count(),
            quarantine,
        )

        self.assertEqual(
            len(self.adapter.live), live
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            replay,
        )

        self.assertEqual(
            self.store.pending_count(),
            int(replay == "RESERVED"),
        )

        self.assertEqual(
            self.coordinator.start(self.peer),
            ("COORDINATOR_BLOCKED", None),
        )

        self.assertEqual(
            self.coordinator.receive_m2(handle, b""),
            "COORDINATOR_BLOCKED",
        )

        self.assertEqual(
            self.coordinator.cancel_staged(handle),
            "COORDINATOR_BLOCKED",
        )

        self.assertTrue(self.store.integrity())

    def test_01_decapsulation_exception(self):

        handle, _, frame = self.stage()

        self.adapter.fail_decap = True

        with self.assertRaisesRegex(
            RuntimeError,
            "Injected decapsulation failure",
        ):
            self.receive(handle, frame)

        self.assertEqual(
            self.adapter.decap_calls, 1
        )

        self.assert_aborted(handle)

    def test_02_malformed_shared_secret(self):

        handle, _, frame = self.stage()

        with patch.object(
            self.adapter,
            "decapsulate",
            return_value=b"S" * 31,
        ) as decap:

            with self.assertRaises(ValueError):
                self.receive(handle, frame)

            decap.assert_called_once()

        self.assert_aborted(handle)

    def test_03_revoke_during_decapsulation(self):

        handle, _, frame = self.stage()

        self.adapter.decap_hook = (
            lambda: self.store.revoke(self.peer)
        )

        self.assertEqual(
            self.receive(handle, frame),
            "UNTRUSTED",
        )

        self.assertEqual(
            self.adapter.decap_calls, 1
        )

        self.assert_aborted(handle)

    def test_04_expire_during_decapsulation(self):

        handle, _, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        def expire():
            self.now = deadline

        self.adapter.decap_hook = expire

        self.assertEqual(
            self.receive(handle, frame),
            "EXPIRED",
        )

        self.assertEqual(
            self.adapter.decap_calls, 1
        )

        self.assert_aborted(handle)

    def test_05_clock_rollback(self):

        handle, _, frame = self.stage()

        def rollback():
            self.now -= 1

        self.adapter.decap_hook = rollback

        with self.assertRaises(ValueError):
            self.receive(handle, frame)

        self.assertEqual(
            self.adapter.decap_calls, 1
        )

        self.assert_aborted(handle)

    def test_06_destruction_failure(self):

        handle, original, frame = self.stage()

        self.adapter.fail_destroy = True

        with self.assertRaisesRegex(
            RuntimeError,
            "Injected destruction failure",
        ):
            self.receive(handle, frame)

        self.assert_blocked(
            handle, "RESERVED", 1, 1
        )

        self.assertIs(
            self.coordinator._quarantine[
                handle.context.replay_key
            ],
            original.ephemeral_handle,
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

        self.assertEqual(
            self.adapter.destroyed, 0
        )

    def test_07_revoke_during_destruction(self):

        handle, _, frame = self.stage()

        destroy = self.adapter.destroy_ephemeral

        def destroy_and_revoke(private_handle):

            destroy(private_handle)

            self.store.revoke(self.peer)

        with patch.object(
            self.adapter,
            "destroy_ephemeral",
            side_effect=destroy_and_revoke,
        ):

            self.assertEqual(
                self.receive(handle, frame),
                "UNTRUSTED",
            )

        self.assert_aborted(handle)

    def test_08_expire_during_destruction(self):

        handle, _, frame = self.stage()

        deadline = self.coordinator.snapshot(
            handle
        )[4]

        destroy = self.adapter.destroy_ephemeral

        def destroy_and_expire(private_handle):

            destroy(private_handle)

            self.now = deadline

        with patch.object(
            self.adapter,
            "destroy_ephemeral",
            side_effect=destroy_and_expire,
        ):

            self.assertEqual(
                self.receive(handle, frame),
                "EXPIRED",
            )

        self.assert_aborted(handle)

    def test_09_durable_abort_failure(self):

        handle, _, frame = self.stage()

        self.adapter.fail_decap = True

        with patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED",
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Durable abort unresolved",
            ):
                self.receive(handle, frame)

        self.assert_blocked(
            handle, "RESERVED", 0, 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )

    def test_10_post_commit_exception(self):

        handle, _, frame = self.stage()

        self.adapter.fail_decap = True

        abort = self.store.abort_reservation

        def abort_then_fail(*args):

            self.assertEqual(
                abort(*args), "ABORTED"
            )

            raise RuntimeError(
                "Injected post-commit failure"
            )

        with patch.object(
            self.store,
            "abort_reservation",
            side_effect=abort_then_fail,
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Injected post-commit failure",
            ):
                self.receive(handle, frame)

        self.assert_blocked(
            handle, "ABORTED", 0, 0
        )

        self.assertEqual(
            self.adapter.destroy_attempts, 1
        )


class TestM2AdversarialDelete(
    M2AdversarialRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM2AdversarialWal(
    M2AdversarialRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
