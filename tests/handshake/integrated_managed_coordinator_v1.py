"""Explicit managed persistence for Linux research M1-M4 staging only."""
from contextlib import contextmanager

from integrated_initiator_admission_v1 import InitiatorAdmissionStore
from integrated_managed_connection_v1 import ManagedConnection
from integrated_ownership_v1 import OwnershipInvalid
from integrated_responder_m3_admission_v1 import ResponderM3AdmissionStore
from integrated_v1 import MAX_REVISION, require_integer


class ManagedCoordinatorStore(InitiatorAdmissionStore, ResponderM3AdmissionStore):
    """Reuse the coordinator frame checks without creating a legacy database.

    The caller owns the open connection and must initialize the session schema.
    No automatic installation, key publication or network transmission.
    """

    def __init__(self, connection, *, authority, wrap_keys=None):
        if type(connection) is not ManagedConnection:
            raise ValueError("Expected a managed connection")
        if wrap_keys is not None and not callable(wrap_keys):
            raise ValueError("Expected trusted synthetic key wrapper")
        self._wrap_keys = connection._coordinator_wrapper(authority, wrap_keys)
        self.__traffic = {}
        self.__connection = connection
        self.__authority = authority
        with self._operation():
            pass

    def connect(self):
        raise OwnershipInvalid("Legacy connections disabled for managed coordinator")

    def writer(self):
        raise OwnershipInvalid("Legacy writers disabled for managed coordinator")

    @contextmanager
    def _operation(self, context=None, revision=None, *, retiring=False):
        txn = self.__connection._begin_coordinator_write(authority=self.__authority)
        try:
            status = self.__connection._coordinator_check(
                txn, context, revision, retiring, authority=self.__authority
            )
            yield txn, status
        except BaseException:
            txn.rollback()
            raise
        txn.commit()

    def _inspect_reservation(self, context, revision, deadline_ms, clock):
        with self._operation(context, revision) as (_, status):
            if status != "PREREQUISITES_MET":
                return status
            now = require_integer(clock(), 0, MAX_REVISION, "time")
            return "EXPIRED" if now >= deadline_ms else status

    def _inspect_retirement(self, context, revision):
        with self._operation(context, revision, retiring=True) as (_, status):
            return status

    def trust_snapshot(self, peer):
        with self._operation() as (txn, _):
            return txn.trust_snapshot(peer)

    def reserve(self, context, revision):
        with self._operation() as (txn, _):
            return txn.reserve(context, revision)

    def abort_reservation(self, context, revision):
        with self._operation() as (txn, _):
            return txn.abort_reservation(context, revision)

    def pending_count(self):
        with self._operation() as (txn, _):
            return txn.pending_count()

    def replay_state(self, context):
        with self._operation() as (txn, _):
            return txn.replay_state(context)

    def _prepare_writer(self, item):
        # Both records become usable only after the verified transaction commit.
        with self._operation() as (txn, _):
            status = txn.prepare_intent(item)
            if status != "PREPARED":
                return status
            if txn.acquire_fence(item) != 1:
                raise RuntimeError("New installation fence unavailable")
        return "PREPARED"

    def _install_once(self, item, wrapped, now, deadline, frames):
        result = self.__connection.install_session(
            item, 1, wrapped, now, deadline, authority=self.__authority, **frames
        )
        return result

    def _inspect_installation(self, item, reported):
        return self.__connection.reconcile(
            item, authority=self.__authority, reported_durable=reported
        )

    def _recover_installation(self, item, reported):
        # Never downgrade a reported durable result or fence a conflicting snapshot.
        result = self._inspect_installation(item, reported)
        if reported:
            return result
        if result == "WRITER_UNFENCED":
            fenced = self.__connection.fence_recovery(item, authority=self.__authority)
            if fenced not in ("FENCED", "ALREADY_FENCED", "ALREADY_COMMITTED", "ALREADY_ABORTED"):
                return "CONFLICT"
            result = self._inspect_installation(item, False)
        if result == "ABSENT":
            # finalize_abort checks the records again in the same transaction as both updates.
            outcome = self.__connection.finalize_abort(item, authority=self.__authority)
            if outcome not in ("ABORTED", "ALREADY_ABORTED"):
                return "CONFLICT"
            result = self._inspect_installation(item, False)
        return result

    def _activate_traffic(self, handle, item):
        # Only the exact live coordinator handle is admitted. No SID-only resume.
        self.__traffic[id(handle)] = (handle, item, 0, None)

    def _traffic_entry(self, handle):
        from integrated_message_v1 import MessageRejected
        self.__connection.require_open()
        entry = self.__traffic.get(id(handle))
        if entry is None or entry[0] is not handle:
            raise MessageRejected("Unknown message handle")
        return entry

    def close_traffic(self, handle):
        """Drop local traffic access without changing durable session state."""
        self._traffic_entry(handle)
        del self.__traffic[id(handle)]

    def encrypt_message(self, handle, plaintext):
        """Reserve before sealing. A failed encryption burns the committed counter."""
        from integrated_message_v1 import validate_payload
        validate_payload(plaintext, True)
        _, item, outgoing, incoming = self._traffic_entry(handle)
        step = self.__connection._message_step
        counter = step(item, "reserve", None, (outgoing, incoming), authority=self.__authority)
        expected = (counter + 1, incoming)
        self.__traffic[id(handle)] = (handle, item, *expected)
        return step(item, "seal", plaintext, expected, authority=self.__authority)

    def decrypt_message(self, handle, packet):
        """Return plaintext only after the replay update commits."""
        from integrated_message_v1 import validate_payload
        validate_payload(packet, False)
        _, item, outgoing, incoming = self._traffic_entry(handle)
        counter, plaintext = self.__connection._message_step(
            item, "open", packet, (outgoing, incoming), authority=self.__authority
        )
        self.__traffic[id(handle)] = (handle, item, outgoing, counter)
        return plaintext
