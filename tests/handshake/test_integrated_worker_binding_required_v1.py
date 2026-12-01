"""Mandatory AbortBinding adversarial regression.

Synthetic research tests.
Logical cancellation is not physical zeroization.
"""

import unittest

from types import SimpleNamespace
from unittest.mock import patch

from integrated_v1 import (
    ProtocolState,
    OperationState,
    HANDSHAKE_TIMEOUT_MS,
)

from integrated_worker_cleanup_v1 import (
    AbortBinding,
    cancel_for_abort,
)

import test_integrated_worker_cleanup_v1 as cleanup_fixture


class DerivedBinding(AbortBinding):
    pass


class MandatoryBindingRegression(unittest.TestCase):

    setUp = cleanup_fixture.WorkerCleanupRegression.setUp
    make_binding = cleanup_fixture.WorkerCleanupRegression.make_binding

    def prepare(self, status):

        registry = self.registry

        if status is OperationState.RUNNING:

            ticket = self.ticket
            operation = 1

        elif status is OperationState.READY:

            with registry._lock:

                entry = registry._find(self.handle)

                self.assertIs(entry.ticket, self.ticket)
                self.assertIs(
                    entry.status,
                    OperationState.RUNNING,
                )

                entry.status = OperationState.READY

            ticket = self.ticket
            operation = 1

        elif status is OperationState.IDLE:

            with registry._lock:

                entry = registry._find(self.handle)

                self.assertIs(entry.ticket, self.ticket)

                entry.status = OperationState.IDLE
                entry.ticket = None

            ticket = None
            operation = 1

        else:

            self.fail("Unsupported fixture state")

        binding = AbortBinding(
            state=ProtocolState.IDLE,
            operation=operation,
            revision=1,
            deadline=100 + HANDSHAKE_TIMEOUT_MS,
        )

        self.assertEqual(
            registry.snapshot(self.handle),
            (
                binding.state,
                status,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        return ticket, binding

    def check_rejected(self, status, variant):

        registry = self.registry
        handle = self.handle

        ticket, binding = self.prepare(status)

        before = registry.snapshot(handle)

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)
            self.assertIs(entry.ticket, ticket)

            retained_entry = entry

        args = (
            registry,
            handle,
            ticket,
            binding.revision,
        )

        with patch.object(
            registry,
            "cancel",
            wraps=registry.cancel,
        ) as cancel, patch.object(
            registry,
            "worker_returned",
            wraps=registry.worker_returned,
        ) as worker, patch.object(
            registry,
            "verify_abort_binding",
            wraps=registry.verify_abort_binding,
        ) as verify:

            if variant == "omitted":

                with self.assertRaises(TypeError):

                    cancel_for_abort(*args)

            elif variant == "none":

                with self.assertRaisesRegex(
                    RuntimeError,
                    "Invalid cancellation binding",
                ):

                    cancel_for_abort(
                        *args,
                        binding=None,
                    )

            elif variant == "positional":

                with self.assertRaises(TypeError):

                    cancel_for_abort(
                        *args,
                        binding,
                    )

            elif variant == "duck":

                forged = SimpleNamespace(
                    state=binding.state,
                    operation=binding.operation,
                    revision=binding.revision,
                    deadline=binding.deadline,
                )

                with self.assertRaisesRegex(
                    RuntimeError,
                    "Invalid cancellation binding",
                ):

                    cancel_for_abort(
                        *args,
                        binding=forged,
                    )

            elif variant == "subclass":

                forged = DerivedBinding(
                    state=binding.state,
                    operation=binding.operation,
                    revision=binding.revision,
                    deadline=binding.deadline,
                )

                self.assertIsInstance(
                    forged,
                    AbortBinding,
                )

                self.assertIsNot(
                    type(forged),
                    AbortBinding,
                )

                with self.assertRaisesRegex(
                    RuntimeError,
                    "Invalid cancellation binding",
                ):

                    cancel_for_abort(
                        *args,
                        binding=forged,
                    )

            else:

                self.fail("Unknown bypass variant")

            cancel.assert_not_called()
            worker.assert_not_called()
            verify.assert_not_called()

        self.assertEqual(
            registry.snapshot(handle),
            before,
        )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIs(entry, retained_entry)
            self.assertIs(entry.ticket, ticket)
            self.assertIs(entry.status, status)

            self.assertIs(
                entry.state,
                binding.state,
            )

            self.assertEqual(
                entry.operation,
                binding.operation,
            )

            self.assertEqual(
                entry.revision,
                binding.revision,
            )

            self.assertEqual(
                entry.deadline_ms,
                binding.deadline,
            )

    def check_valid(self, status):

        registry = self.registry
        handle = self.handle

        ticket, binding = self.prepare(status)

        with patch.object(
            registry,
            "cancel",
            wraps=registry.cancel,
        ) as cancel, patch.object(
            registry,
            "worker_returned",
            wraps=registry.worker_returned,
        ) as worker, patch.object(
            registry,
            "verify_abort_binding",
            wraps=registry.verify_abort_binding,
        ) as verify:

            cancel_for_abort(
                registry,
                handle,
                ticket,
                binding.revision,
                binding=binding,
            )

            cancel.assert_called_once_with(handle)

            if status is OperationState.RUNNING:

                worker.assert_called_once_with(
                    handle,
                    ticket,
                )

            else:

                worker.assert_not_called()

            verify.assert_called_once_with(
                handle,
                binding.state,
                binding.operation,
                binding.revision,
                binding.deadline,
            )

        self.assertEqual(
            registry.snapshot(handle),
            (
                binding.state,
                OperationState.ABORT_PENDING,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
        )

        with registry._lock:

            entry = registry._find(handle)

            self.assertIsNotNone(entry)
            self.assertIsNone(entry.ticket)

        self.assertIs(
            registry.verify_abort_binding(
                handle,
                binding.state,
                binding.operation,
                binding.revision,
                binding.deadline,
            ),
            True,
        )

    def test_21_running_binding_omitted(self):

        self.check_rejected(
            OperationState.RUNNING,
            "omitted",
        )

    def test_22_running_explicit_none(self):

        self.check_rejected(
            OperationState.RUNNING,
            "none",
        )

    def test_23_positional_binding(self):

        self.check_rejected(
            OperationState.RUNNING,
            "positional",
        )

    def test_24_duck_typed_binding(self):

        self.check_rejected(
            OperationState.RUNNING,
            "duck",
        )

    def test_25_binding_subclass(self):

        self.check_rejected(
            OperationState.RUNNING,
            "subclass",
        )

    def test_26_idle_binding_omitted(self):

        self.check_rejected(
            OperationState.IDLE,
            "omitted",
        )

    def test_27_idle_explicit_none(self):

        self.check_rejected(
            OperationState.IDLE,
            "none",
        )

    def test_28_ready_binding_omitted(self):

        self.check_rejected(
            OperationState.READY,
            "omitted",
        )

    def test_29_ready_explicit_none(self):

        self.check_rejected(
            OperationState.READY,
            "none",
        )

    def test_30_valid_idle_binding(self):

        self.check_valid(
            OperationState.IDLE,
        )

    def test_31_valid_ready_binding(self):

        self.check_valid(
            OperationState.READY,
        )

    def test_32_valid_running_binding(self):

        self.check_valid(
            OperationState.RUNNING,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
