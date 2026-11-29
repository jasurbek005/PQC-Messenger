"""Integrated coordinator context registry.

Host research model only.
No authentication or installation authority.
"""

from dataclasses import dataclass
from threading import Lock

from integrated_v1 import (
    ContextIdentity,
    OperationTicket,
    ProtocolState,
    OperationState,
    Role,
    MAX_REVISION,
    GLOBAL_LIMIT,
    PEER_LIMIT,
    HANDSHAKE_TIMEOUT_MS,
    require_integer,
    require_revision,
    ticket_matches,
)


@dataclass(frozen=True)
class ContextHandle:
    context: ContextIdentity
    generation: int


@dataclass
class _Entry:
    handle: ContextHandle
    revision: int
    deadline_ms: int
    state: ProtocolState
    operation: int = 0
    status: OperationState = OperationState.IDLE
    ticket: OperationTicket | None = None


class ContextRegistry:

    def __init__(self):
        self._lock = Lock()
        self._entries = {}
        self._generation = 0

    def _find(self, handle):
        if type(handle) is not ContextHandle:
            return None

        entry = self._entries.get(
            handle.context.replay_key
        )

        if entry is None:
            return None

        if entry.handle is not handle:
            return None

        return entry

    def register(self, context, revision, now_ms):
        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        require_revision(revision)

        require_integer(
            now_ms, 0,
            MAX_REVISION - HANDSHAKE_TIMEOUT_MS,
            "time"
        )

        with self._lock:
            key = context.replay_key

            if key in self._entries:
                return "DUPLICATE", None

            if len(self._entries) >= GLOBAL_LIMIT:
                return "GLOBAL_LIMIT", None

            peer_count = sum(
                entry.handle.context.peer_identity
                == context.peer_identity
                for entry in self._entries.values()
            )

            if peer_count >= PEER_LIMIT:
                return "PEER_LIMIT", None

            if self._generation == MAX_REVISION:
                return "EXHAUSTED", None

            self._generation += 1

            handle = ContextHandle(
                context, self._generation
            )

            state = (
                ProtocolState.IDLE
                if context.role is Role.INITIATOR
                else ProtocolState.PRE_M2
            )

            self._entries[key] = _Entry(
                handle,
                revision,
                now_ms + HANDSHAKE_TIMEOUT_MS,
                state
            )

            return "REGISTERED", handle

    def issue(self, handle, now_ms, revision):
        require_revision(revision)
        require_integer(
            now_ms, 0, MAX_REVISION, "time"
        )

        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return None

            if entry.status is not OperationState.IDLE:
                return None

            if revision != entry.revision:
                return None

            if now_ms >= entry.deadline_ms:
                return None

            if entry.operation == MAX_REVISION:
                return None

            operation = entry.operation + 1

            ticket = OperationTicket(
                handle.context,
                handle.generation,
                operation,
                entry.state,
                entry.revision,
                entry.deadline_ms
            )

            entry.operation = operation
            entry.ticket = ticket
            entry.status = OperationState.RUNNING

            return ticket

    def complete(
        self, handle, ticket, now_ms, revision
    ):
        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return False

            if entry.status is not OperationState.RUNNING:
                return False

            if not ticket_matches(
                entry.ticket,
                ticket,
                handle.context,
                handle.generation,
                entry.operation,
                entry.state,
                revision,
                now_ms
            ):
                return False

            entry.status = OperationState.READY

            return True

    def owns_ready(self, handle, ticket):
        """Check exact READY ticket ownership.

        Structural ownership only, not authentication.
        Expiry and revocation do not prevent cleanup.
        """

        if type(ticket) is not OperationTicket:
            return False

        with self._lock:
            entry = self._find(handle)

            return (
                entry is not None
                and entry.status is OperationState.READY
                and entry.ticket is ticket
            )

    def discard_ready(self, handle, ticket):
        """Discard a candidate without extending deadline."""

        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return False

            if entry.status is not OperationState.READY:
                return False

            if entry.ticket is not ticket:
                return False

            entry.ticket = None
            entry.status = OperationState.IDLE

            return True

    def advance(self, handle, ticket, now_ms, revision):
        """Structural transition only, not authentication."""

        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return False

            if entry.status is not OperationState.READY:
                return False

            if not ticket_matches(
                entry.ticket,
                ticket,
                handle.context,
                handle.generation,
                entry.operation,
                entry.state,
                revision,
                now_ms
            ):
                return False

            transitions = {
                (Role.INITIATOR, ProtocolState.IDLE):
                    ProtocolState.WAIT_M2,

                (Role.INITIATOR, ProtocolState.WAIT_M2):
                    ProtocolState.WAIT_M4,

                (Role.RESPONDER, ProtocolState.PRE_M2):
                    ProtocolState.WAIT_M3,
            }

            target = transitions.get(
                (handle.context.role, entry.state)
            )

            if target is None:
                return False

            entry.state = target
            entry.ticket = None
            entry.status = OperationState.IDLE

            return True

    def cancel(self, handle):
        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return "NOT_FOUND"

            if entry.status is OperationState.RUNNING:
                entry.status = OperationState.CANCEL_PENDING
                return "WAIT_WORKER"

            if entry.status is OperationState.CANCEL_PENDING:
                return "WAIT_WORKER"

            entry.ticket = None
            entry.status = OperationState.ABORT_PENDING

            return "ABORT_PENDING"

    def worker_returned(self, handle, ticket):
        """Logical acknowledgement, not physical wipe."""

        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return False

            if entry.status is not OperationState.CANCEL_PENDING:
                return False

            if entry.ticket is not ticket:
                return False

            entry.ticket = None
            entry.status = OperationState.ABORT_PENDING

            return True

    def verify_abort_binding(
        self,
        handle,
        expected_state,
        expected_operation,
        expected_revision,
        expected_deadline,
    ):
        """Verify logical abort ownership under registry lock."""
        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return False

            return (
                entry.state is expected_state
                and entry.status is OperationState.ABORT_PENDING
                and entry.ticket is None
                and entry.operation == expected_operation
                and entry.revision == expected_revision
                and entry.deadline_ms == expected_deadline
            )


    def snapshot(self, handle):
        with self._lock:
            entry = self._find(handle)

            if entry is None:
                return None

            return (
                entry.state,
                entry.status,
                entry.operation,
                entry.revision,
                entry.deadline_ms
            )

    def count(self):
        with self._lock:
            return len(self._entries)
