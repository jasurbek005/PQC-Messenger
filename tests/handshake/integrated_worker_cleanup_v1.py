"""Strict cancellation contract for synchronous research.

Logical acknowledgement is not physical zeroization.
Caller must hold the coordinator lock.
"""

from integrated_v1 import (
    OperationState,
    OperationTicket,
)


def cancel_for_abort(registry, handle, ticket, revision):

    before = registry.snapshot(handle)

    if type(before) is not tuple or len(before) != 5:
        raise RuntimeError("Cancellation snapshot unresolved")

    state, status, operation, stored_revision, deadline = before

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
