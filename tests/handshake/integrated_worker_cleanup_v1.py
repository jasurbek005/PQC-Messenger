from dataclasses import dataclass
from integrated_v1 import ProtocolState
from integrated_registry_v1 import ContextHandle

"""Strict cancellation contract for synchronous research.

Logical acknowledgement is not physical zeroization.
Caller must hold the coordinator lock.
"""

from integrated_v1 import (
    ContextIdentity,
    MAX_REVISION,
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


def require_idle_binding(
    registry,
    handle,
    binding,
    *,
    message="IDLE transition binding mismatch",
):
    """Verify released ticket ownership after a transition.

    Structural verification only.
    This does not provide cross-call atomicity.
    """

    if (
        type(handle) is not ContextHandle
        or type(handle.context) is not ContextIdentity
        or type(handle.generation) is not int
        or not 1 <= handle.generation <= MAX_REVISION
        or type(binding) is not AbortBinding
        or type(binding.state) is not ProtocolState
        or type(binding.operation) is not int
        or type(binding.revision) is not int
        or type(binding.deadline) is not int
        or not 0 <= binding.operation <= MAX_REVISION
        or not 1 <= binding.revision <= MAX_REVISION
        or not 1 <= binding.deadline <= MAX_REVISION
    ):
        raise RuntimeError(message)

    current = registry.snapshot(handle)

    if (
        type(current) is not tuple
        or len(current) != 5
        or current[0] is not binding.state
        or current[1] is not OperationState.IDLE
        or type(current[2]) is not int
        or type(current[3]) is not int
        or type(current[4]) is not int
        or current[2] != binding.operation
        or current[3] != binding.revision
        or current[4] != binding.deadline
    ):
        raise RuntimeError(message)

    if registry.owns_idle(handle) is not True:
        raise RuntimeError(message)



def require_running_binding(
    registry,
    handle,
    ticket,
    binding,
    *,
    message="RUNNING issue binding mismatch",
):
    """Verify issued ticket before publication or crypto work.

    Structural and identity verification.
    Does not provide cross-call atomicity.
    """

    if (
        type(handle) is not ContextHandle
        or type(handle.context) is not ContextIdentity
        or type(handle.generation) is not int
        or not 1 <= handle.generation <= MAX_REVISION
        or type(binding) is not AbortBinding
        or type(binding.state) is not ProtocolState
        or type(binding.operation) is not int
        or type(binding.revision) is not int
        or type(binding.deadline) is not int
        or not 1 <= binding.operation <= MAX_REVISION
        or not 1 <= binding.revision <= MAX_REVISION
        or not 1 <= binding.deadline <= MAX_REVISION
    ):
        raise RuntimeError(message)

    if (
        type(ticket) is not OperationTicket
        or type(ticket.context) is not ContextIdentity
        or type(ticket.generation) is not int
        or type(ticket.operation) is not int
        or type(ticket.revision) is not int
        or type(ticket.deadline_ms) is not int
        or type(ticket.expected_state) is not ProtocolState
        or ticket.context != handle.context
        or ticket.generation != handle.generation
        or ticket.operation != binding.operation
        or ticket.revision != binding.revision
        or ticket.deadline_ms != binding.deadline
        or ticket.expected_state is not binding.state
    ):
        raise RuntimeError(message)

    current = registry.snapshot(handle)

    if (
        type(current) is not tuple
        or len(current) != 5
        or current[0] is not binding.state
        or current[1] is not OperationState.RUNNING
        or type(current[2]) is not int
        or type(current[3]) is not int
        or type(current[4]) is not int
        or current[2] != binding.operation
        or current[3] != binding.revision
        or current[4] != binding.deadline
    ):
        raise RuntimeError(message)

    if registry.owns_running(handle, ticket) is not True:
        raise RuntimeError(message)



def cancel_for_abort(
    registry, handle, ticket, revision,
    *, binding,
):
    before = registry.snapshot(handle)

    if type(before) is not tuple or len(before) != 5:
        raise RuntimeError("Cancellation snapshot unresolved")

    state, status, operation, stored_revision, deadline = before

    if (
        type(state) is not ProtocolState
        or type(status) is not OperationState
        or type(operation) is not int
        or type(stored_revision) is not int
        or type(deadline) is not int
    ):
        raise RuntimeError(
            "Invalid cancellation snapshot metadata"
        )

    if (
        not 0 <= operation <= MAX_REVISION
        or not 1 <= stored_revision <= MAX_REVISION
        or not 1 <= deadline <= MAX_REVISION
    ):
        raise RuntimeError(
            "Cancellation snapshot metadata out of range"
        )

    if (
        type(handle) is not ContextHandle
        or type(handle.context) is not ContextIdentity
        or type(handle.generation) is not int
        or not 1 <= handle.generation <= MAX_REVISION
    ):
        raise RuntimeError(
            "Invalid cancellation handle metadata"
        )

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
        type(revision) is not int
        or not 1 <= revision <= MAX_REVISION
    ):
        raise RuntimeError(
            "Invalid cancellation caller revision"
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

    if status not in (
        OperationState.IDLE,
        OperationState.RUNNING,
        OperationState.CANCEL_PENDING,
        OperationState.READY,
        OperationState.ABORT_PENDING,
    ):
        raise RuntimeError(
            "Invalid cancellation operation status"
        )

    if status in (
        OperationState.RUNNING,
        OperationState.CANCEL_PENDING,
        OperationState.READY,
    ):
        if type(ticket) is not OperationTicket:
            raise RuntimeError(
                "Cancellation ticket mismatch"
            )

        if (
            type(ticket.context) is not ContextIdentity
            or type(ticket.generation) is not int
            or type(ticket.operation) is not int
            or type(ticket.expected_state) is not ProtocolState
            or type(ticket.revision) is not int
            or type(ticket.deadline_ms) is not int
        ):
            raise RuntimeError(
                "Invalid cancellation ticket metadata"
            )

        if (
            not 1 <= ticket.generation <= MAX_REVISION
            or not 1 <= ticket.operation <= MAX_REVISION
            or not 1 <= ticket.revision <= MAX_REVISION
            or not 1 <= ticket.deadline_ms <= MAX_REVISION
        ):
            raise RuntimeError(
                "Cancellation ticket metadata out of range"
            )

        if (
            ticket.context != handle.context
            or ticket.generation != handle.generation
            or ticket.expected_state is not state
            or ticket.operation != operation
            or ticket.revision != revision
            or ticket.deadline_ms != deadline
        ):
            raise RuntimeError("Cancellation ticket mismatch")

    if status is OperationState.IDLE:
        if ticket is not None:
            raise RuntimeError(
                "Cancellation IDLE caller ticket mismatch"
            )

        if registry.owns_idle(handle) is not True:
            raise RuntimeError(
                "Cancellation IDLE ownership mismatch"
            )

    if status is OperationState.RUNNING:
        if registry.owns_running(handle, ticket) is not True:
            raise RuntimeError(
                "Cancellation RUNNING ownership mismatch"
            )

    if status is OperationState.CANCEL_PENDING:
        if registry.owns_cancel_pending(
            handle, ticket
        ) is not True:
            raise RuntimeError(
                "Cancellation CANCEL_PENDING ownership mismatch"
            )

    if status is OperationState.READY:
        if registry.owns_ready(handle, ticket) is not True:
            raise RuntimeError(
                "Cancellation READY ownership mismatch"
            )

    if status is OperationState.ABORT_PENDING:
        if ticket is not None:
            raise RuntimeError(
                "Cancellation ABORT_PENDING caller ticket mismatch"
            )

        if registry.owns_abort_pending(handle) is not True:
            raise RuntimeError(
                "Cancellation ABORT_PENDING ownership mismatch"
            )

    result = registry.cancel(handle)

    if type(result) is not str:
        raise RuntimeError("Cancellation unresolved")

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

    after = registry.snapshot(handle)

    if (
        type(after) is not tuple
        or len(after) != 5
        or after[0] is not expected[0]
        or after[1] is not OperationState.ABORT_PENDING
        or type(after[2]) is not int
        or type(after[3]) is not int
        or type(after[4]) is not int
        or after != expected
    ):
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
