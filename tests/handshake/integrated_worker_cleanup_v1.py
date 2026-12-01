from dataclasses import dataclass
from integrated_v1 import ProtocolState

"""Strict cancellation contract for synchronous research.

Logical acknowledgement is not physical zeroization.
Caller must hold the coordinator lock.
"""

from integrated_v1 import (
    OperationState,
    OperationTicket,
)



@dataclass(frozen=True)
class AbortBinding:
    """Caller-owned expected cancellation metadata."""

    state: ProtocolState
    operation: int
    revision: int
    deadline: int


def cancel_for_abort(
    registry, handle, ticket, revision,
    *, binding=None,
):
    before = registry.snapshot(handle)

    if type(before) is not tuple or len(before) != 5:
        raise RuntimeError("Cancellation snapshot unresolved")

    state, status, operation, stored_revision, deadline = before

    if binding is not None:

        if type(binding) is not AbortBinding:
            raise RuntimeError(
                "Invalid cancellation binding"
            )

        if (
            type(binding.state) is not ProtocolState
            or type(binding.operation) is not int
            or type(binding.revision) is not int
            or type(binding.deadline) is not int
        ):
            raise RuntimeError(
                "Invalid cancellation binding"
            )

        if (
            state is not binding.state
            or operation != binding.operation
            or stored_revision != binding.revision
            or revision != binding.revision
            or deadline != binding.deadline
        ):
            raise RuntimeError(
                "Caller cancellation binding mismatch"
            )

    if stored_revision != revision:
        raise RuntimeError("Cancellation revision mismatch")

    if status in (
        OperationState.RUNNING,
        OperationState.CANCEL_PENDING,
        OperationState.READY,
    ):
        if (
            type(ticket) is not OperationTicket
            or ticket.context != handle.context
            or ticket.generation != handle.generation
            or ticket.expected_state is not state
            or ticket.operation != operation
            or ticket.revision != revision
            or ticket.deadline_ms != deadline
        ):
            raise RuntimeError("Cancellation ticket mismatch")

    if status is OperationState.READY:
        if registry.owns_ready(handle, ticket) is not True:
            raise RuntimeError(
                "Cancellation READY ownership mismatch"
            )

    result = registry.cancel(handle)

    if result == "WAIT_WORKER":
        if (
            status not in (
                OperationState.RUNNING,
                OperationState.CANCEL_PENDING,
            )
            or ticket is None
        ):
            raise RuntimeError("Missing worker ticket")

        acknowledged = registry.worker_returned(
            handle, ticket
        )

        if acknowledged is not True:
            raise RuntimeError(
                "Worker acknowledgement failed"
            )

    elif result == "ABORT_PENDING":
        if status in (
            OperationState.RUNNING,
            OperationState.CANCEL_PENDING,
        ):
            raise RuntimeError(
                "Worker acknowledgement bypassed"
            )

    else:
        raise RuntimeError("Cancellation unresolved")

    expected = (
        state,
        OperationState.ABORT_PENDING,
        operation,
        revision,
        deadline,
    )

    if registry.snapshot(handle) != expected:
        raise RuntimeError("Abort state mismatch")

    verified = registry.verify_abort_binding(
        handle,
        state,
        operation,
        revision,
        deadline,
    )

    if verified is not True:
        raise RuntimeError("Abort ownership unresolved")
