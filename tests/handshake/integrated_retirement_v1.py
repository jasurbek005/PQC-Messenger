"""Durable registry retirement research foundation.

No production ownership or publication authority.
Caller must resolve secret ownership before retirement.
"""

from integrated_v1 import OperationState
from integrated_registry_v1 import ContextRegistry
from integrated_admission_v1 import AdmissionStore


class RetirementRegistry(ContextRegistry):

    def retire_aborted(self, handle, store):

        if not isinstance(store, AdmissionStore):
            raise ValueError("Invalid store")

        with self._lock:

            entry = self._find(handle)

            if entry is None:
                return "NOT_FOUND"

            if entry.status is not OperationState.ABORT_PENDING:
                return "INVALID_STATE"

            if entry.ticket is not None:
                return "WORKER_PENDING"

            context = entry.handle.context

            with store.writer() as db:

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
                    entry.revision,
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

            del self._entries[context.replay_key]

            return "RETIRED"


    def _retire_unreserved(self, handle):
        """Internal path after definitive admission rejection.

        Caller must establish that this attempt created
        no durable reservation and started no crypto work.
        Never use after an uncertain storage outcome.
        """

        with self._lock:

            entry = self._find(handle)

            if entry is None:
                return "NOT_FOUND"

            if entry.status is not OperationState.ABORT_PENDING:
                return "INVALID_STATE"

            if entry.ticket is not None:
                return "WORKER_PENDING"

            if entry.operation != 0:
                return "OPERATION_STARTED"

            del self._entries[handle.context.replay_key]

            return "RETIRED"
