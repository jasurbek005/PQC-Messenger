"""Independent M1 cancellation binding adversarial tests."""

import unittest

from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
    HANDSHAKE_TIMEOUT_MS,
)

from test_integrated_initiator_ownership_v1 import (
    InitiatorOwnershipRegression,
)


class M1BindingRegression:

    setUp = InitiatorOwnershipRegression.setUp
    start = InitiatorOwnershipRegression.start

    replay_states = (
        InitiatorOwnershipRegression.replay_states
    )

    assert_quarantined = (
        InitiatorOwnershipRegression.assert_quarantined
    )

    def assert_no_installation(self):
        with self.store.writer() as db:
            for table in ("intent", "session"):
                count = db.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]

                self.assertEqual(count, 0)

    def check_corruption(self, phase, field, value):
        registry = self.coordinator._registry

        captured = []

        original_advance = registry.advance

        def corrupt(handle, expected_status):
            with registry._lock:
                entry = registry._find(handle)

                self.assertIsNotNone(entry)

                self.assertIs(
                    entry.status,
                    expected_status,
                )

                original_ticket = entry.ticket

                setattr(entry, field, value)

                captured.append(
                    (handle, original_ticket)
                )

        def fail_completion(handle, ticket, *args):
            corrupt(
                handle,
                OperationState.RUNNING,
            )

            raise RuntimeError(
                "Injected completion failure"
            )

        def fail_issue(handle, *args):
            corrupt(
                handle,
                OperationState.IDLE,
            )

            return None

        def fail_after_advance(handle, ticket, *args):
            result = original_advance(
                handle, ticket, *args
            )

            self.assertIs(result, True)

            corrupt(
                handle,
                OperationState.IDLE,
            )

            # Return the real successful transition.
            # A staging failure will then enter cleanup.
            return result

        class RejectStaging(dict):
            def __setitem__(self, key, value):
                raise RuntimeError(
                    "Injected staging failure"
                )

        if phase == "completion":
            fault = patch.object(
                registry,
                "complete",
                side_effect=fail_completion,
            )

        elif phase == "before_issue":
            fault = patch.object(
                registry,
                "issue",
                side_effect=fail_issue,
            )

        elif phase == "after_advance":
            fault = patch.object(
                registry,
                "advance",
                side_effect=fail_after_advance,
            )

        else:
            raise AssertionError("Unknown phase")

        from contextlib import ExitStack

        with ExitStack() as stack:
            stack.enter_context(fault)

            if phase == "after_advance":
                stack.enter_context(
                    patch.object(
                        self.coordinator,
                        "_candidates",
                        RejectStaging(),
                    )
                )

            cancel = stack.enter_context(
                patch.object(
                    registry,
                    "cancel",
                    wraps=registry.cancel,
                )
            )

            worker = stack.enter_context(
                patch.object(
                    registry,
                    "worker_returned",
                    wraps=registry.worker_returned,
                )
            )

            abort = stack.enter_context(
                patch.object(
                    self.store,
                    "abort_reservation",
                    wraps=self.store.abort_reservation,
                )
            )

            retire = stack.enter_context(
                patch.object(
                    registry,
                    "retire_aborted",
                    wraps=registry.retire_aborted,
                )
            )

            unreserved = stack.enter_context(
                patch.object(
                    registry,
                    "_retire_unreserved",
                    wraps=registry._retire_unreserved,
                )
            )

            with self.assertRaisesRegex(
                RuntimeError,
                "Caller cancellation binding mismatch",
            ):
                self.start()

            cancel.assert_not_called()
            worker.assert_not_called()
            abort.assert_not_called()
            retire.assert_not_called()
            unreserved.assert_not_called()

        self.assertEqual(len(captured), 1)

        handle, original_ticket = captured[0]

        self.assertTrue(
            self.coordinator.blocked()
        )

        self.assertEqual(
            self.coordinator.registry_count(), 1
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertEqual(
            self.replay_states(),
            [("RESERVED",)],
        )

        with registry._lock:
            entry = registry._find(handle)

            self.assertIsNotNone(entry)

            self.assertEqual(
                getattr(entry, field),
                value,
            )

            self.assertIs(
                entry.ticket,
                original_ticket,
            )

            expected_status = (
                OperationState.RUNNING
                if phase == "completion"
                else OperationState.IDLE
            )

            self.assertIs(
                entry.status,
                expected_status,
            )

        if phase == "before_issue":
            self.assertIsNone(original_ticket)

            self.assertEqual(
                self.adapter.generated, 0
            )

            self.assertEqual(
                self.adapter.destroy_attempts, 0
            )

            self.assertEqual(
                self.adapter.destroyed, 0
            )

            self.assertEqual(
                len(self.adapter.live), 0
            )

            self.assertEqual(
                self.coordinator.quarantine_count(), 0
            )

            self.assertEqual(
                self.coordinator.staged_count(), 0
            )

        else:
            self.assert_quarantined(attempts=0)

            self.assertIs(
                self.coordinator._quarantine[
                    handle.context.replay_key
                ],
                self.adapter.live[0],
            )

            if phase == "completion":
                self.assertIsNotNone(original_ticket)

            else:
                self.assertIsNone(original_ticket)

        self.assert_no_installation()

        self.assertTrue(
            self.store.integrity()
        )

        self.assertEqual(
            self.start(),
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

    def test_01_protocol_state_corruption(self):
        self.check_corruption(
            "completion",
            "state",
            ProtocolState.WAIT_M2,
        )

    def test_02_operation_corruption(self):
        self.check_corruption(
            "completion",
            "operation",
            2,
        )

    def test_03_revision_corruption(self):
        self.check_corruption(
            "completion",
            "revision",
            2,
        )

    def test_04_deadline_corruption(self):
        self.check_corruption(
            "completion",
            "deadline_ms",
            self.now + HANDSHAKE_TIMEOUT_MS + 1,
        )

    def test_05_before_issue_corruption(self):
        self.check_corruption(
            "before_issue",
            "operation",
            1,
        )

    def test_06_after_transition_corruption(self):
        self.check_corruption(
            "after_advance",
            "state",
            ProtocolState.IDLE,
        )


class TestM1BindingDelete(
    M1BindingRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestM1BindingWal(
    M1BindingRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
