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

            result = store._inspect_retirement(context, entry.revision)
            if result != "RETIRABLE":
                return result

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
