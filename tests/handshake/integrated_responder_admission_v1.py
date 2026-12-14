"""Responder authenticated admission research model.

No encapsulation or network publication authority.
Reservation exceptions must be treated as uncertain.
"""

from dataclasses import dataclass

from integrated_v1 import (
    ContextIdentity,
    Role,
    MAX_REVISION,
    HANDSHAKE_TIMEOUT_MS,
    require_bytes,
    require_integer,
    require_revision,
)

from integrated_crypto_v1 import (
    CryptoAdapter,
    checked_frame,
)

from integrated_m1_v1 import verify_m1
from integrated_m2_v1 import check_m1_binding
from integrated_admission_v1 import AdmissionStore


@dataclass(frozen=True, repr=False)
class AuthenticatedM1:
    context: ContextIdentity
    revision: int
    frame: bytes
    received_ms: int
    deadline_ms: int


def authenticate_m1(
    store,
    adapter,
    local_identity,
    frame,
    clock,
):
    """Authenticate without allocating durable state."""

    if not isinstance(store, AdmissionStore):
        raise ValueError("Invalid store")

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid adapter")

    require_bytes(
        local_identity, 1984, "local identity"
    )

    if not callable(clock):
        raise ValueError("Invalid clock")

    received = require_integer(
        clock(), 0,
        MAX_REVISION - HANDSHAKE_TIMEOUT_MS,
        "time"
    )

    deadline = received + HANDSHAKE_TIMEOUT_MS

    try:
        require_bytes(frame, 8601, "M1")
        checked_frame(frame, 1, frame[12:44])
    except ValueError:
        return "INVALID_FRAME", None

    if frame[2028:4012] != local_identity:
        return "IDENTITY_MISMATCH", None

    peer = frame[44:2028]

    if peer == local_identity:
        return "IDENTITY_MISMATCH", None

    context = ContextIdentity(
        Role.RESPONDER,
        local_identity,
        peer,
        frame[12:44]
    )

    trust = store.trust_snapshot(peer)

    if trust is None or trust[1:] != (1, 0):
        return "UNTRUSTED", None

    revision = require_revision(trust[0])

    if not verify_m1(adapter, context, frame):
        return "AUTHENTICATION_FAILED", None

    if store.trust_snapshot(peer) != (
        revision, 1, 0
    ):
        return "UNTRUSTED", None

    now = require_integer(
        clock(), received, MAX_REVISION, "time"
    )

    if now >= deadline:
        return "EXPIRED", None

    return "AUTHENTICATED", AuthenticatedM1(
        context,
        revision,
        frame,
        received,
        deadline
    )


class ResponderAdmissionStore(AdmissionStore):

    def inspect_m2_staging(
        self,
        context,
        revision,
        m1,
        m2,
        deadline_ms,
        clock,
    ):
        """Diagnostic only, not publication authority."""

        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        if context.role is not Role.RESPONDER:
            raise ValueError("Responder role required")

        require_revision(revision)

        require_integer(
            deadline_ms, 1,
            MAX_REVISION, "deadline"
        )

        if not callable(clock):
            raise ValueError("Invalid clock")

        try:
            check_m1_binding(context, m1)

            checked_frame(
                m2, 2, context.handshake_id
            )
        except ValueError:
            return "INVALID_FRAME"

        return self._inspect_reservation(context, revision, deadline_ms, clock)

    def _inspect_reservation(self, context, revision, deadline_ms, clock):
        with self.writer() as db:

            trust = db.execute(
                """SELECT revision,trusted,exhausted
                   FROM trust WHERE peer=?""",
                (context.peer_identity,)
            ).fetchone()

            if trust != (revision, 1, 0):
                return "UNTRUSTED"

            replay = db.execute(
                """SELECT role,local_identity,peer,
                          handshake_id,revision,state
                   FROM replay WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            expected = (
                int(context.role),
                context.local_identity,
                context.peer_identity,
                context.handshake_id,
                revision,
                "RESERVED"
            )

            if replay != expected:
                return "INVALID_RESERVATION"

            if db.execute(
                "SELECT 1 FROM intent WHERE replay_key=?",
                (context.replay_key,)
            ).fetchone() is not None:
                return "INTENT_EXISTS"

            if db.execute(
                "SELECT 1 FROM session WHERE replay_key=?",
                (context.replay_key,)
            ).fetchone() is not None:
                return "SESSION_EXISTS"

            now = require_integer(
                clock(), 0, MAX_REVISION, "time"
            )

            if now >= deadline_ms:
                return "EXPIRED"

            return "PREREQUISITES_MET"
