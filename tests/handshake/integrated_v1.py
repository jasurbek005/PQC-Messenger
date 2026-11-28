"""Integrated handshake research reference.

Not a production handshake implementation.
No production security approval.
"""

import hashlib

from dataclasses import dataclass
from enum import Enum, IntEnum


MAX_REVISION = (1 << 63) - 1

IDENTITY_SIZE = 1984
HANDSHAKE_ID_SIZE = 32

HANDSHAKE_TIMEOUT_MS = 60000

GLOBAL_LIMIT = 64
PEER_LIMIT = 2
WORKER_LIMIT = 4
QUEUE_LIMIT = 16

CACHE_LIMIT = 256
CACHE_TTL_MS = 300000

REPLAY_DOMAIN = b"PQC-Messenger-HS-v1-Replay"


class Role(IntEnum):
    INITIATOR = 1
    RESPONDER = 2


class ProtocolState(Enum):
    IDLE = "IDLE"
    WAIT_M2 = "WAIT_M2"
    PRE_M2 = "PRE_M2"
    WAIT_M3 = "WAIT_M3"
    WAIT_M4 = "WAIT_M4"
    COMMITTING = "COMMITTING"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"
    ESTABLISHED = "ESTABLISHED"
    ABORTED = "ABORTED"


class OperationState(Enum):
    IDLE = "IDLE"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    READY = "READY"
    CANCEL_PENDING = "CANCEL_PENDING"
    ABORT_PENDING = "ABORT_PENDING"
    COMMITTING = "COMMITTING"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"
    TERMINAL = "TERMINAL"


class Owner(Enum):
    COORDINATOR = "COORDINATOR"
    CRYPTO_WORKER = "CRYPTO_WORKER"
    COMMIT_WORKER = "COMMIT_WORKER"
    NONE = "NONE"


class ReplayState(Enum):
    RESERVED = "RESERVED"
    RECOVERY = "RECOVERY"
    CONSUMED = "CONSUMED"
    ABORTED = "ABORTED"


class RecoveryResult(Enum):
    COMPLETE = "COMPLETE"
    ABSENT = "ABSENT"
    PARTIAL = "PARTIAL"
    CONFLICT = "CONFLICT"
    CORRUPT = "CORRUPT"
    UNAVAILABLE = "UNAVAILABLE"


def require_bytes(value, size, name):
    if type(value) is not bytes:
        raise ValueError(name + " must be immutable bytes")

    if len(value) != size:
        raise ValueError(name + " length")

    return value


def require_integer(value, minimum, maximum, name):
    if type(value) is not int:
        raise ValueError(name + " type")

    if not minimum <= value <= maximum:
        raise ValueError(name + " range")

    return value


def require_revision(value):
    return require_integer(
        value, 1, MAX_REVISION, "revision"
    )


def next_revision(value):
    require_revision(value)

    if value == MAX_REVISION:
        raise OverflowError("Trust revision exhausted")

    return value + 1


@dataclass(frozen=True)
class ContextIdentity:
    role: Role
    local_identity: bytes
    peer_identity: bytes
    handshake_id: bytes

    def __post_init__(self):
        if type(self.role) is not Role:
            raise ValueError("Invalid role")

        require_bytes(
            self.local_identity,
            IDENTITY_SIZE,
            "local identity"
        )

        require_bytes(
            self.peer_identity,
            IDENTITY_SIZE,
            "peer identity"
        )

        require_bytes(
            self.handshake_id,
            HANDSHAKE_ID_SIZE,
            "handshake ID"
        )

        if self.local_identity == self.peer_identity:
            raise ValueError("Identical identities")

    @property
    def replay_key(self):
        return hashlib.sha256(
            REPLAY_DOMAIN
            + bytes([self.role])
            + self.local_identity
            + self.peer_identity
            + self.handshake_id
        ).digest()


@dataclass(frozen=True, eq=False)
class OperationTicket:
    context: ContextIdentity
    generation: int
    operation: int
    expected_state: ProtocolState
    revision: int
    deadline_ms: int

    def __post_init__(self):
        if type(self.context) is not ContextIdentity:
            raise ValueError("Invalid context")

        require_integer(
            self.generation, 1,
            MAX_REVISION, "generation"
        )

        require_integer(
            self.operation, 1,
            MAX_REVISION, "operation"
        )

        require_revision(self.revision)

        require_integer(
            self.deadline_ms, 1,
            MAX_REVISION, "deadline"
        )

        if type(self.expected_state) is not ProtocolState:
            raise ValueError("Invalid protocol state")

        allowed = {
            Role.INITIATOR: {
                ProtocolState.IDLE,
                ProtocolState.WAIT_M2,
                ProtocolState.WAIT_M4
            },
            Role.RESPONDER: {
                ProtocolState.PRE_M2,
                ProtocolState.WAIT_M3
            }
        }

        if self.expected_state not in allowed[self.context.role]:
            raise ValueError("Role/state mismatch")


def ticket_matches(
    issued,
    returned,
    context,
    generation,
    operation,
    state,
    revision,
    now_ms
):
    if type(issued) is not OperationTicket:
        return False

    if returned is not issued:
        return False

    if type(context) is not ContextIdentity:
        return False

    if type(state) is not ProtocolState:
        return False

    try:
        require_integer(
            generation, 1, MAX_REVISION, "generation"
        )

        require_integer(
            operation, 1, MAX_REVISION, "operation"
        )

        require_revision(revision)

        require_integer(
            now_ms, 0, MAX_REVISION, "time"
        )

    except ValueError:
        return False

    return (
        issued.context == context
        and issued.generation == generation
        and issued.operation == operation
        and issued.expected_state is state
        and issued.revision == revision
        and now_ms < issued.deadline_ms
    )
