"""Strict issue-phase RUNNING binding verification."""

import unittest

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
)

from integrated_worker_cleanup_v1 import (
    require_running_binding,
)

import test_integrated_running_ownership_v1 as fixtures


class RunningBindingRegression(unittest.TestCase):

    setUp = fixtures.RunningOwnershipRegression.setUp

    def verify(self, **overrides):
        args = {
            "registry": self.registry,
            "handle": self.handle,
            "ticket": self.ticket,
            "binding": self.binding,
        }
        args.update(overrides)
        return require_running_binding(**args)

    def check_rejected(self, **overrides):
        before = self.registry.snapshot(self.handle)

        with self.assertRaisesRegex(
            RuntimeError,
            "^RUNNING issue binding mismatch$",
        ):
            self.verify(**overrides)

        self.assertEqual(
            self.registry.snapshot(self.handle),
            before,
        )

        self.assertEqual(self.registry.count(), 1)

        self.assertIs(
            self.registry.owns_running(
                self.handle, self.ticket
            ),
            True,
        )

    def test_01_valid_ticket(self):
        before = self.registry.snapshot(self.handle)

        self.assertIsNone(self.verify())

        self.assertEqual(
            self.registry.snapshot(self.handle),
            before,
        )

        self.assertIs(
            self.registry.owns_running(
                self.handle, self.ticket
            ),
            True,
        )

    def test_02_forged_ticket(self):
        forged = replace(self.ticket)
        self.assertIsNot(forged, self.ticket)
        self.check_rejected(ticket=forged)

    def test_03_missing_ticket(self):
        self.check_rejected(ticket=None)

    def test_04_duck_typed_ticket(self):
        forged = SimpleNamespace(**{
            field: getattr(self.ticket, field)
            for field in (
                "context",
                "generation",
                "operation",
                "revision",
                "deadline_ms",
                "expected_state",
            )
        })

        self.check_rejected(ticket=forged)

    def test_05_invalid_handle(self):
        self.check_rejected(handle=None)

    def test_06_invalid_binding(self):
        self.check_rejected(binding=None)

    def test_07_wrong_operation(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                operation=self.binding.operation + 1,
            )
        )

    def test_08_wrong_revision(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                revision=self.binding.revision + 1,
            )
        )

    def test_09_wrong_deadline(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                deadline=self.binding.deadline + 1,
            )
        )

    def test_10_wrong_state(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                state=ProtocolState.WAIT_M2,
            )
        )

    def test_11_boolean_operation(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                operation=True,
            )
        )

    def test_12_boolean_revision(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                revision=True,
            )
        )

    def test_13_zero_operation(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                operation=0,
            )
        )

    def test_14_zero_revision(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                revision=0,
            )
        )

    def test_15_zero_deadline(self):
        self.check_rejected(
            binding=replace(
                self.binding,
                deadline=0,
            )
        )

    def test_16_invalid_snapshots(self):
        before = self.registry.snapshot(self.handle)

        invalid = (
            None,
            list(before),
            before[:4],
            before + (None,),
            (before[0], OperationState.IDLE, *before[2:]),
            (before[0], OperationState.READY, *before[2:]),
            (before[0], before[1], True, *before[3:]),
            (before[0], before[1], before[2], True, before[4]),
            (before[0], before[1], before[2] + 1, *before[3:]),
            (*before[:3], before[3] + 1, before[4]),
            (*before[:4], before[4] + 1),
        )

        for index, value in enumerate(invalid):
            with self.subTest(index=index):
                with patch.object(
                    self.registry,
                    "snapshot",
                    return_value=value,
                ), patch.object(
                    self.registry,
                    "owns_running",
                    wraps=self.registry.owns_running,
                ) as owns:

                    with self.assertRaisesRegex(
                        RuntimeError,
                        "^RUNNING issue binding mismatch$",
                    ):
                        self.verify()

                    owns.assert_not_called()

                self.assertEqual(
                    self.registry.snapshot(self.handle),
                    before,
                )

    def test_17_false_ownership(self):
        before = self.registry.snapshot(self.handle)

        for value in (False, None, 0, 1, "True"):
            with self.subTest(value=value):
                with patch.object(
                    self.registry,
                    "owns_running",
                    return_value=value,
                ) as owns:

                    with self.assertRaisesRegex(
                        RuntimeError,
                        "^RUNNING issue binding mismatch$",
                    ):
                        self.verify()

                    owns.assert_called_once_with(
                        self.handle, self.ticket
                    )

                self.assertEqual(
                    self.registry.snapshot(self.handle),
                    before,
                )

    def test_18_ownership_exception(self):
        fault = RuntimeError("Injected ownership failure")
        before = self.registry.snapshot(self.handle)

        with patch.object(
            self.registry,
            "owns_running",
            side_effect=fault,
        ):
            with self.assertRaises(RuntimeError) as raised:
                self.verify()

        self.assertIs(raised.exception, fault)

        self.assertEqual(
            self.registry.snapshot(self.handle),
            before,
        )

    def test_19_snapshot_exception(self):
        fault = RuntimeError("Injected snapshot failure")
        before = self.registry.snapshot(self.handle)

        with patch.object(
            self.registry,
            "snapshot",
            side_effect=fault,
        ):
            with self.assertRaises(RuntimeError) as raised:
                self.verify()

        self.assertIs(raised.exception, fault)

        self.assertEqual(
            self.registry.snapshot(self.handle),
            before,
        )

    def test_20_no_registry_mutation(self):
        before = self.registry.snapshot(self.handle)

        with patch.object(
            self.registry,
            "cancel",
            wraps=self.registry.cancel,
        ) as cancel, patch.object(
            self.registry,
            "worker_returned",
            wraps=self.registry.worker_returned,
        ) as worker, patch.object(
            self.registry,
            "advance",
            wraps=self.registry.advance,
        ) as advance, patch.object(
            self.registry,
            "issue",
            wraps=self.registry.issue,
        ) as issue:

            self.verify()
            self.check_rejected(ticket=replace(self.ticket))

            cancel.assert_not_called()
            worker.assert_not_called()
            advance.assert_not_called()
            issue.assert_not_called()

        self.assertEqual(
            self.registry.snapshot(self.handle),
            before,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
