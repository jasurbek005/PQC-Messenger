"""Adversarial responder M3/M4 regression.

Synthetic provider and controlled fault injection.
No production security certification.
"""

import unittest

from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import OperationState
from integrated_m4_v1 import build_m4

from test_integrated_receive_m3_v1 import (
    ReceiveM3Regression,
)

from test_integrated_m4_cancellation_v1 import (
    M4CancellationRegression,
)


class M3AdversarialRegression:

    setUp = ReceiveM3Regression.setUp
    stage = ReceiveM3Regression.stage
    assert_aborted = ReceiveM3Regression.assert_aborted
    assert_blocked = M4CancellationRegression.assert_blocked

    def receive(self, handle, third):
        return self.coordinator.receive_m3(
            handle, third.frame
        )

    def assert_no_installation(self):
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

    def test_01_builder_exception(self):
        handle, _, third = self.stage()

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=RuntimeError(
                "Injected builder failure"
            ),
        ):
            with self.assertRaises(RuntimeError):
                self.receive(handle, third)

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_02_revoke_during_builder(self):
        handle, _, third = self.stage()

        def injected(*args, **kwargs):
            result = build_m4(*args, **kwargs)

            self.store.revoke(self.initiator)

            return result

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=injected,
        ):
            self.assertEqual(
                self.receive(handle, third),
                "UNTRUSTED",
            )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_03_retrust_during_builder(self):
        handle, _, third = self.stage()

        def injected(*args, **kwargs):
            result = build_m4(*args, **kwargs)

            self.store.revoke(self.initiator)
            self.store.retrust(self.initiator)

            return result

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=injected,
        ):
            self.assertEqual(
                self.receive(handle, third),
                "UNTRUSTED",
            )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_04_expiry_during_builder(self):
        handle, _, third = self.stage()

        def injected(*args, **kwargs):
            result = build_m4(*args, **kwargs)

            self.now = 61000

            return result

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=injected,
        ):
            self.assertEqual(
                self.receive(handle, third),
                "EXPIRED",
            )

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_05_clock_rollback(self):
        handle, _, third = self.stage()

        def injected(*args, **kwargs):
            result = build_m4(*args, **kwargs)

            self.now = 999

            return result

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=injected,
        ):
            with self.assertRaises(ValueError):
                self.receive(handle, third)

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_06_wrong_candidate_context(self):
        handle, _, third = self.stage()

        def injected(*args, **kwargs):
            status, candidate = build_m4(
                *args, **kwargs
            )

            self.assertEqual(status, "M4_BUILT")

            wrong_context = replace(
                candidate.context,
                handshake_id=b"X" * 32,
            )

            return status, replace(
                candidate,
                context=wrong_context,
            )

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=injected,
        ):
            with self.assertRaises(RuntimeError):
                self.receive(handle, third)

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_07_unexpected_builder_status(self):
        handle, _, third = self.stage()

        with patch(
            "integrated_responder_v1.build_m4",
            return_value=("UNKNOWN_STATUS", None),
        ):
            with self.assertRaises(RuntimeError):
                self.receive(handle, third)

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_08_m4_inspection_failure(self):
        handle, _, third = self.stage()

        with patch.object(
            self.store,
            "inspect_m4_staging",
            side_effect=RuntimeError(
                "Injected storage inspection failure"
            ),
        ):
            with self.assertRaises(RuntimeError):
                self.receive(handle, third)

        self.assert_aborted(handle)
        self.assert_no_installation()

    def test_09_abort_failure_after_builder_error(self):
        handle, _, third = self.stage()

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=RuntimeError(
                "Injected builder failure"
            ),
        ), patch.object(
            self.store,
            "abort_reservation",
            return_value="BLOCKED",
        ):
            with self.assertRaises(RuntimeError):
                self.receive(handle, third)

        self.assert_blocked(handle)

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "RESERVED",
        )

        self.assertIs(
            self.coordinator.snapshot(handle)[1],
            OperationState.ABORT_PENDING,
        )

        self.assert_no_installation()

    def test_10_abort_committed_then_exception(self):
        handle, _, third = self.stage()

        abort = self.store.abort_reservation

        def uncertain_abort(*args, **kwargs):
            self.assertEqual(
                abort(*args, **kwargs),
                "ABORTED",
            )

            raise RuntimeError(
                "Injected post-commit failure"
            )

        with patch(
            "integrated_responder_v1.build_m4",
            side_effect=RuntimeError(
                "Injected builder failure"
            ),
        ), patch.object(
            self.store,
            "abort_reservation",
            side_effect=uncertain_abort,
        ):
            with self.assertRaises(RuntimeError):
                self.receive(handle, third)

        self.assert_blocked(handle)

        self.assertEqual(
            self.coordinator.staged_count(), 0
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.replay_state(handle.context),
            "ABORTED",
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

        self.assert_no_installation()


class TestM3AdversarialDelete(
    M3AdversarialRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM3AdversarialWal(
    M3AdversarialRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
