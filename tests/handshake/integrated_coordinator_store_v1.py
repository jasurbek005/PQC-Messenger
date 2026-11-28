"""Coordinator persistence foundation.

Research reference only.
No production authentication or publication approval.
"""

from integrated_v1 import (
    ContextIdentity,
    require_revision,
)

from integrated_cache_v1 import CacheStore


class CoordinatorStore(CacheStore):

    def abort_reservation(self, context, revision):
        """Abort an exact pre-intent reservation.

        Caller must resolve worker ownership first.
        Reservations with installation intent require
        the separate fenced recovery path.
        """

        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        require_revision(revision)

        with self.writer() as db:

            row = db.execute(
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
            )

            if row is None:
                return "NOT_FOUND"

            if row[:5] != expected:
                return "CONFLICT"

            intent = db.execute(
                """SELECT 1 FROM intent
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            session = db.execute(
                """SELECT 1 FROM session
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            if intent is not None:
                return "RECOVERY_REQUIRED"

            if session is not None:
                return "CONFLICT"

            if row[5] == "ABORTED":
                return "ALREADY_ABORTED"

            if row[5] != "RESERVED":
                return "BLOCKED"

            changed = db.execute(
                """UPDATE replay SET state='ABORTED'
                   WHERE replay_key=?
                   AND revision=?
                   AND state='RESERVED'""",
                (context.replay_key, revision)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Abort CAS failed")

            return "ABORTED"
