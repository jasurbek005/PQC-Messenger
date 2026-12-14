"""Initiator admission persistence foundation.

Research reference only.
Modeled publication, not network transmission.
Does not independently establish authentication.
"""

from integrated_v1 import (
    ContextIdentity,
    Role,
    MAX_REVISION,
    require_integer,
    require_revision,
)

from integrated_crypto_v1 import checked_frame

from integrated_coordinator_store_v1 import (
    CoordinatorStore,
)


class AdmissionStore(CoordinatorStore):

    def inspect_m1_publication(
        self,
        context,
        revision,
        frame,
        deadline_ms,
        clock,
    ):
        """Check publication prerequisites.

        The injected clock must be trusted and monotonic.
        A successful result is diagnostic only and must
        not be reused as a later network authorization.
        """

        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        if context.role is not Role.INITIATOR:
            raise ValueError("Initiator role required")

        require_revision(revision)

        require_integer(
            deadline_ms, 1,
            MAX_REVISION, "deadline"
        )

        if not callable(clock):
            raise ValueError("Invalid clock")

        try:
            checked_frame(
                frame, 1, context.handshake_id
            )
        except ValueError:
            return "INVALID_FRAME"

        if frame[44:2028] != context.local_identity:
            return "IDENTITY_MISMATCH"

        if frame[2028:4012] != context.peer_identity:
            return "IDENTITY_MISMATCH"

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

            intent = db.execute(
                """SELECT 1 FROM intent
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            if intent is not None:
                return "INTENT_EXISTS"

            session = db.execute(
                """SELECT 1 FROM session
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            if session is not None:
                return "SESSION_EXISTS"

            now_ms = require_integer(
                clock(), 0, MAX_REVISION, "time"
            )

            if now_ms >= deadline_ms:
                return "EXPIRED"

            return "PREREQUISITES_MET"

    def _inspect_retirement(self, context, revision):
        with self.writer() as db:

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
                "ABORTED"
            )

            if replay != expected:
                return "NOT_DURABLY_ABORTED"

            intent = db.execute(
                """SELECT 1 FROM intent
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            if intent is not None:
                return "INTENT_EXISTS"

            session = db.execute(
                """SELECT 1 FROM session
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            if session is not None:
                return "SESSION_EXISTS"

        return "RETIRABLE"
