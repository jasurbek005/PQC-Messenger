"""Managed SQLite connection lifecycle primitive.

Linux host research only.

No public SQL or cursor interface is provided yet.
This module does not authorize coordinator integration
or automatic orphan recovery.

Cooperating-caller API boundary, not a Python sandbox.
"""

from contextlib import closing
import os
import sqlite3
import threading

from integrated_schema_policy_v1 import SchemaVerificationError, initialize_main_schema, verify_main_schema
from integrated_store_v1 import reserve_in_transaction
from integrated_trust_sql_v1 import ENROLL_PEER, TRUST_SNAPSHOT, TrustOperation, update_trust

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
    NestedConnectionCleanupBusy,
)

from integrated_ownership_v1 import (
    OwnershipInvalid,
)


class ManagedConnectionError(RuntimeError):
    pass


class ManagedConnectionCleanupFailed(
    ManagedConnectionError
):
    pass


class ManagedWriteTransaction:
    """A connection-bound write transaction with explicit commit and rollback."""

    def __init__(self, connection):
        self.__connection = connection

    def enroll_peer(self, peer):
        """Return whether this transaction inserted the peer; commit makes it durable."""
        return self.__connection._peer_operation(self, peer, operation=TrustOperation.ENROLL)

    def trust_snapshot(self, peer):
        """Return (revision, trusted, exhausted) or None in this transaction."""
        return self.__connection._peer_operation(self, peer, operation=TrustOperation.SNAPSHOT)

    def revoke_peer(self, peer):
        return self.__connection._peer_operation(self, peer, operation=TrustOperation.REVOKE)

    def retrust_peer(self, peer):
        return self.__connection._peer_operation(self, peer, operation=TrustOperation.RETRUST)

    def reserve(self, context, revision):
        """Reserve this handshake provisionally until the transaction commits."""
        return self.__connection._reserve_replay(self, context, revision)

    def prepare_intent(self, binding):
        """Record provisional installation intent. This does not authenticate a peer."""
        return self.__connection._prepare_intent(self, binding)

    def acquire_fence(self, binding):
        """Return provisional 1 or None. Only use the fence after verified commit."""
        return self.__connection._acquire_fence(self, binding)

    def abort_reservation(self, context, revision):
        """Abort a pre-intent reservation after worker ownership is resolved.

        An existing intent requires recovery. Results are provisional until commit.
        """
        return self.__connection._abort_reservation(self, context, revision)

    def pending_count(self):
        """Count replay records awaiting completion in this transaction."""
        return self.__connection._pending_count(self)

    def replay_state(self, context):
        """Read a replay record in this write transaction after schema verification."""
        return self.__connection._replay_state(self, context)

    def verify_schema(self):
        """Verify main schema matches the pinned reference without issuing DDL."""
        self.__connection._verify_schema(self)

    def commit(self):
        self.__connection._finish_write(self, commit=True)

    def rollback(self):
        self.__connection._finish_write(self, commit=False)


class ManagedConnection:

    def __init__(self, owner, *, authority, key_protector=None):

        if type(owner) is not DatabaseOwnership:
            raise TypeError(
                "DatabaseOwnership required"
            )

        if authority is None:
            raise ValueError(
                "Managed authority required"
            )

        if key_protector is not None:
            from integrated_key_protection_v1 import SessionKeyProtector
            if type(key_protector) is not SessionKeyProtector:
                raise TypeError("Expected SessionKeyProtector")
        self.__protector = key_protector
        self.__send_reservation = None
        self.__owner = owner
        self.__authority = authority

        self.__pid = os.getpid()
        self.__thread = threading.current_thread()

        self.__mutex = threading.RLock()

        self.__state = "NEW"
        self.__token = None
        self.__connection = None
        self.__retained = False

    def _require_resource_binding(
        self, owner, authority
    ):
        """Verify immutable managed resource binding."""
        self._require_context()

        if (
            self.__owner is not owner
            or self.__authority is not authority
        ):
            raise OwnershipInvalid(
                "Managed resource binding mismatch"
            )

    def _require_retention_admission(self):
        """Permit retention only before resource acquisition."""

        self._require_context()

        if (
            self.__state != "OPENING"
            or self.__connection is not None
            or self.__token is not None
            or self.__retained
        ):
            raise OwnershipInvalid(
                "Managed retention admission state mismatch"
            )

    def _require_token_admission(self):
        self._require_context()

        if (
            self.__state != "OPENING"
            or not self.__retained
            or self.__connection is not None
            or self.__token is not None
        ):
            raise OwnershipInvalid(
                "Connection token admission state mismatch"
            )

    def _require_token_use(self, token):
        self._require_context()

        if (
            self.__state not in ("OPENING", "OPEN")
            or not self.__retained
            or self.__connection is None
            or self.__token is not token
        ):
            raise OwnershipInvalid(
                "Connection token use state mismatch"
            )

    def _require_token_retirement(self, token):
        self._require_context()

        if (
            self.__state != "CLOSING"
            or not self.__retained
            or self.__connection is not None
            or self.__token is not token
        ):
            raise OwnershipInvalid(
                "Connection token retirement state mismatch"
            )

    def _require_cleanup_admission(self):
        """Validate a retained resource before cleanup."""

        self._require_context()

        if (
            self.__state not in ("OPENING", "OPEN")
            or not self.__retained
        ):
            raise OwnershipInvalid(
                "Managed cleanup admission state mismatch"
            )

    def _require_retention_release(self):
        """Verify completed wrapper cleanup before release."""

        self._require_context()

        if (
            self.__state != "CLOSING"
            or self.__connection is not None
            or self.__token is not None
            or not self.__retained
        ):
            raise OwnershipInvalid(
                "Managed resource cleanup is incomplete"
            )

    def _require_failure_retention(self):
        """Permit resource restoration only after failure."""

        self._require_context()

        if self.__state != "CLEANUP_FAILED":
            raise OwnershipInvalid(
                "Managed resource failure state mismatch"
            )

    def _require_context(self):

        if os.getpid() != self.__pid:
            raise OwnershipInvalid(
                "Connection process identity mismatch"
            )

        if threading.current_thread() is not self.__thread:
            raise ManagedConnectionError(
                "Connection thread identity mismatch"
            )

    @property
    def state(self):

        self._require_context()

        with self.__mutex:
            return self.__state

    def _require_open(self):

        if self.__state != "OPEN":
            raise ManagedConnectionError(
                "Connection is not open"
            )

        self.__owner.require_connection_operation(
            self,
            self.__token,
            authority=self.__authority,
        )

    def require_open(self):

        self._require_context()

        with self.__mutex:
            self._require_open()

    def initialize_schema(self, *, authority, journal_mode, with_intent=False, with_sessions=False):
        """Return True for creation or False for a verified match, after commit."""
        self._require_context()
        if authority is not self.__authority:
            raise OwnershipInvalid("Schema initialization authority mismatch")
        if type(with_intent) is not bool or type(with_sessions) is not bool:
            raise ValueError("Expected boolean schema options")
        if type(journal_mode) is not str or journal_mode not in ("DELETE", "WAL"):
            raise ValueError("Expected journal mode DELETE or WAL")
        with self.__mutex:
            transaction = self.begin_write()
            try:
                created = self.__owner._initialize_schema(
                    self, self.__token, transaction, journal_mode, with_intent, with_sessions,
                    authority=authority
                )
            except BaseException:
                # A failed rollback retains the binding and chains the original error.
                transaction.rollback()
                raise
            transaction.commit()
            return created

    def _initialize_schema_sql(self, journal_mode, with_intent, with_sessions):
        from integrated_schema_policy_v1 import KEY_CHECK_SCHEMA
        db = self.__connection
        with closing(db.execute(
            "SELECT 1 FROM main.sqlite_schema WHERE lower(substr(name,1,7)) != 'sqlite_' LIMIT 1"
        )) as cursor:
            empty = cursor.fetchone() is None
        changed = initialize_main_schema(
            db, journal_mode, with_intent=with_intent, with_sessions=with_sessions
        )
        if empty and self.__protector is not None:
            if not with_sessions:
                raise ValueError("Protected initialization requires with_sessions=True")
            db.execute(KEY_CHECK_SCHEMA).close()
            db.execute("INSERT INTO main.key_check VALUES (1,?)",
                       (self.__protector._new_check(),)).close()
            verify_main_schema(db, require_sessions=True)
        self._check_protection_sql()
        return changed

    def _check_protection_sql(self):
        with closing(self.__connection.execute(
            "SELECT 1 FROM main.sqlite_schema WHERE type='table' AND name='key_check'"
        )) as cursor:
            protected = cursor.fetchone() is not None
        if protected != (self.__protector is not None):
            raise SchemaVerificationError("KEY_POLICY", "key_check", "Wrapping policy mismatch")
        if protected:
            self.__protector._verify_check(self.__connection)

    def _coordinator_wrapper(self, authority, synthetic):
        if authority is not self.__authority:
            raise OwnershipInvalid("Coordinator authority mismatch")
        if self.__protector is None:
            return synthetic
        if synthetic is not None:
            raise ValueError("Synthetic wrapper disabled for protected storage")
        return self.__protector.wrap

    def install_session(self, binding, fence, wrapped, now_ms, deadline_ms, *,
                        authority, m3=None, m4=None):
        """Commit session data using an already committed fence.

        DURABLE is a persistence result only. Reconcile before publication.
        """
        from integrated_managed_install_v1 import validate_install
        self._require_context()
        if authority is not self.__authority:
            raise OwnershipInvalid("Installation authority mismatch")
        request = validate_install(binding, fence, wrapped, now_ms, deadline_ms, m3, m4)
        with self.__mutex:
            self._require_open()
            if request is None:
                return "EXPIRED"
            transaction = self.begin_write()
            try:
                outcome = self.__owner._install_session(
                    self, self.__token, transaction, request, authority=authority
                )
            except BaseException:
                transaction.rollback()
                raise
            if outcome is not None:
                transaction.rollback()
                return outcome
            transaction.commit()
            return "DURABLE"

    def restart_recovery(self, local_identity, *, authority, inspect_keys=(),
                         abort_keys=(), reported_durable=()):
        """Inspect pending rows before admission. Only abort explicitly named keys."""
        from integrated_restart_v1 import validate_request
        self._require_context()
        if authority is not self.__authority:
            raise OwnershipInvalid("Restart authority mismatch")
        request = validate_request(local_identity, inspect_keys, abort_keys, reported_durable)
        with self.__mutex:
            self._require_open()
            return self.__owner._restart_recovery(
                self, self.__token, ManagedWriteTransaction(self), request, authority=authority
            )

    def _restart_recovery_sql(self, request):
        from integrated_restart_v1 import restart_in_transaction
        verify_main_schema(self.__connection, require_sessions=True)
        self._check_protection_sql()
        return restart_in_transaction(self.__connection, *request, protector=self.__protector)

    def reconcile(self, binding, *, authority, reported_durable=False):
        """Inspect one stable snapshot without changing installation state."""
        return self._recover_session("inspect", binding, authority, reported_durable)

    def fence_recovery(self, binding, *, authority):
        """Invalidate an interrupted writer before attempting an abort."""
        return self._recover_session("fence", binding, authority, False)

    def finalize_abort(self, binding, *, authority, reported_durable=False):
        """Only abort an absent installation after its writer has been fenced."""
        return self._recover_session("abort", binding, authority, reported_durable)

    def _recover_session(self, action, binding, authority, reported):
        from integrated_managed_recovery_v1 import canonical_binding
        self._require_context()
        if authority is not self.__authority:
            raise OwnershipInvalid("Recovery authority mismatch")
        if type(reported) is not bool:
            raise ValueError("Expected boolean reported_durable")
        item = canonical_binding(binding)
        with self.__mutex:
            txn = self.begin_write()
            try:
                result = self.__owner._recover_session(
                    self, self.__token, txn, action, item, reported, authority=authority
                )
            except BaseException:
                txn.rollback()
                raise
            txn.commit()
            return result

    def _begin_coordinator_write(self, *, authority):
        self._require_context()
        if authority is not self.__authority:
            raise OwnershipInvalid("Coordinator authority mismatch")
        return self.begin_write()

    def _coordinator_check(self, txn, context, revision, retiring, *, authority):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._coordinator_check(
                self, self.__token, txn, context, revision, retiring, authority=authority
            )

    def _coordinator_check_sql(self, context, revision, retiring):
        db = self.__connection
        verify_main_schema(db, require_sessions=True)
        self._check_protection_sql()
        if context is None:
            return None

        def one(sql, value):
            with closing(db.execute(sql, (value,))) as cursor:
                return cursor.fetchone()

        if not retiring and one("SELECT revision,trusted,exhausted FROM main.trust WHERE peer=?",
               context.peer_identity) != (revision, 1, 0):
            return "UNTRUSTED"
        key = context.replay_key
        if one("""SELECT role,local_identity,peer,handshake_id,revision,state
                  FROM main.replay WHERE replay_key=?""", key) != (
            int(context.role), context.local_identity, context.peer_identity,
            context.handshake_id, revision,
            "ABORTED" if retiring else "RESERVED"
        ):
            return "NOT_DURABLY_ABORTED" if retiring else "INVALID_RESERVATION"
        if one("SELECT 1 FROM main.intent WHERE replay_key=?", key):
            return "INTENT_EXISTS"
        if one("SELECT 1 FROM main.session WHERE replay_key=?", key):
            return "SESSION_EXISTS"
        return "RETIRABLE" if retiring else "PREREQUISITES_MET"

    def _recover_session_sql(self, action, binding, reported):
        from integrated_managed_recovery_v1 import recover_in_transaction
        verify_main_schema(self.__connection, require_sessions=True)
        self._check_protection_sql()
        return recover_in_transaction(self.__connection, action, binding, reported, protector=self.__protector)

    def _message_step(self, item, action, data, expected, *, authority):
        self._require_context()
        if authority is not self.__authority:
            raise OwnershipInvalid("Message authority mismatch")
        with self.__mutex:
            grant = self.__send_reservation
            self.__send_reservation = None
            if action == "seal" and (grant is None or grant[0] is not item or grant[1] != expected):
                raise OwnershipInvalid("Missing one-use send reservation")
            txn = self.begin_write()
            try:
                result = self.__owner._message_step(
                    self, self.__token, txn, item, action, data, expected, authority=authority
                )
            except BaseException:
                txn.rollback()
                raise
            txn.commit()
            if action == "reserve":
                self.__send_reservation = (item, (result + 1, expected[1]))
            return result

    def _message_sql(self, item, action, data, expected):
        from integrated_message_v1 import process
        verify_main_schema(self.__connection, require_sessions=True)
        self._check_protection_sql()
        return process(self.__connection, self.__protector, item, action, data, expected)

    def _install_session_sql(self, request):
        from integrated_managed_install_v1 import install_in_transaction
        verify_main_schema(self.__connection, require_sessions=True)
        self._check_protection_sql()
        if self.__protector is not None:
            self.__protector.unwrap(request[0], request[2])
        return install_in_transaction(self.__connection, *request)

    def begin_write(self):
        self._require_context()
        with self.__mutex:
            self._require_open()
            transaction = ManagedWriteTransaction(self)
            self.__owner._begin_write(
                self, self.__token, transaction, authority=self.__authority
            )
            return transaction

    def _prepare_intent(self, transaction, binding):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._prepare_intent(
                self, self.__token, transaction, binding, authority=self.__authority
            )

    def _acquire_fence(self, transaction, binding):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._acquire_fence(
                self, self.__token, transaction, binding, authority=self.__authority
            )

    def _acquire_fence_sql(self, binding):
        db = self.__connection
        ctx = binding.context
        # Only the initial writer can claim zero. Recovery owns later transitions.
        with closing(db.execute(
            """UPDATE main.intent SET fence=1
               WHERE replay_key=? AND installation_id=? AND sid=? AND th5=?
                 AND generation=? AND revision=? AND state='PENDING' AND fence=0
                 AND EXISTS (
                     SELECT 1 FROM main.replay AS r
                     JOIN main.trust AS t ON t.peer=r.peer
                     WHERE r.replay_key=intent.replay_key AND r.state='RESERVED'
                       AND r.role=? AND r.local_identity=? AND r.peer=? AND r.handshake_id=?
                       AND r.revision=intent.revision AND t.revision=r.revision
                       AND t.trusted=1 AND t.exhausted=0
                 )""",
            (binding.replay_key, binding.installation_id, binding.sid, binding.th5,
             binding.generation, binding.revision, int(ctx.role), ctx.local_identity,
             ctx.peer_identity, ctx.handshake_id),
        )) as cursor:
            if cursor.rowcount not in (0, 1) or not db.in_transaction:
                raise ManagedConnectionError("Unexpected installation fence outcome")
            return 1 if cursor.rowcount == 1 else None

    def _prepare_intent_sql(self, binding):
        db = self.__connection
        ctx = binding.context
        key = binding.replay_key

        def one(sql, args):
            with closing(db.execute(sql, args)) as cursor:
                return cursor.fetchone()

        if one("SELECT revision,trusted,exhausted FROM main.trust WHERE peer=?",
               (ctx.peer_identity,)) != (binding.revision, 1, 0):
            return "UNTRUSTED"
        if one("""SELECT role,local_identity,peer,handshake_id,revision,state
                  FROM main.replay WHERE replay_key=?""", (key,)) != (
            int(ctx.role), ctx.local_identity, ctx.peer_identity, ctx.handshake_id,
            binding.revision, "RESERVED"
        ):
            return "INVALID_RESERVATION"
        values = (binding.installation_id, binding.sid, binding.th5,
                  binding.generation, binding.revision)
        existing = one("""SELECT installation_id,sid,th5,generation,revision,state
                          FROM main.intent WHERE replay_key=?""", (key,))
        if existing is not None:
            return "ALREADY_PREPARED" if existing == (*values, "PENDING") else "CONFLICT"
        if one("SELECT 1 FROM main.intent WHERE installation_id=? OR sid=?", values[:2]):
            return "CONFLICT"
        with closing(db.execute(
            """INSERT INTO main.intent
               (replay_key,installation_id,sid,th5,generation,revision,fence,state)
               VALUES (?,?,?,?,?,?,0,'PENDING')""", (key, *values)
        )) as cursor:
            if cursor.rowcount != 1 or not db.in_transaction:
                raise ManagedConnectionError("Intent preparation failed")
        return "PREPARED"

    def _abort_reservation(self, transaction, context, revision):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._abort_reservation(
                self, self.__token, transaction, context, revision, authority=self.__authority
            )

    def _abort_reservation_sql(self, context, revision, has_intent):
        db = self.__connection
        key = context.replay_key
        expected = (int(context.role), context.local_identity, context.peer_identity,
                    context.handshake_id, revision)
        with closing(db.execute(
            """SELECT role, local_identity, peer, handshake_id, revision, state
               FROM main.replay WHERE replay_key=?""", (key,)
        )) as cursor:
            row = cursor.fetchone()
        if row is None:
            return "NOT_FOUND"
        if row[:5] != expected:
            return "CONFLICT"
        if has_intent:
            with closing(db.execute(
                "SELECT 1 FROM main.intent WHERE replay_key=?", (key,)
            )) as cursor:
                if cursor.fetchone() is not None:
                    return "RECOVERY_REQUIRED"
            with closing(db.execute(
                "SELECT 1 FROM main.sqlite_schema WHERE type='table' AND name='session'"
            )) as cursor:
                sessions = cursor.fetchone() is not None
            if sessions:
                with closing(db.execute(
                    "SELECT 1 FROM main.session WHERE replay_key=?", (key,)
                )) as cursor:
                    if cursor.fetchone() is not None:
                        return "CONFLICT"
        if row[5] == "ABORTED":
            return "ALREADY_ABORTED"
        if row[5] != "RESERVED":
            return "BLOCKED"
        with closing(db.execute(
            """UPDATE main.replay SET state='ABORTED'
               WHERE replay_key=? AND role=? AND local_identity=? AND peer=?
                 AND handshake_id=? AND revision=? AND state='RESERVED'""",
            (key, *expected),
        )) as cursor:
            if cursor.rowcount != 1 or not db.in_transaction:
                raise ManagedConnectionError("Replay abort transition failed")
        return "ABORTED"

    def _reserve_replay(self, transaction, context, revision):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._reserve_replay(
                self, self.__token, transaction, context, revision, authority=self.__authority
            )

    def _reserve_replay_sql(self, context, revision):
        result = reserve_in_transaction(self.__connection, context, revision)
        if not self.__connection.in_transaction:
            raise ManagedConnectionError("SQLite transaction ended during replay reservation")
        return result

    def _pending_count(self, transaction):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._pending_count(
                self, self.__token, transaction, authority=self.__authority
            )

    def _pending_count_sql(self):
        raw = self.__connection
        cursor = raw.execute(
            "SELECT COUNT(*) FROM main.replay WHERE state IN ('RESERVED','RECOVERY')"
        )
        try:
            count, = cursor.fetchone()
        finally:
            cursor.close()
        if type(count) is not int or count < 0 or not raw.in_transaction:
            raise ManagedConnectionError("Invalid pending count or transaction ended")
        return count

    def _replay_state(self, transaction, context):
        self._require_context()
        with self.__mutex:
            self._require_open()
            return self.__owner._replay_state(
                self, self.__token, transaction, context, authority=self.__authority
            )

    def _replay_state_sql(self, key):
        raw = self.__connection
        cursor = raw.execute("SELECT state FROM main.replay WHERE replay_key=?", (key,))
        try:
            row = cursor.fetchone()
            if row is not None and (
                row[0] not in ("RESERVED", "RECOVERY", "CONSUMED", "ABORTED")
                or cursor.fetchone() is not None
            ):
                raise ManagedConnectionError("Invalid replay state record")
        finally:
            cursor.close()
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite transaction ended during replay lookup")
        return None if row is None else row[0]

    def _verify_schema(self, transaction):
        self._require_context()
        with self.__mutex:
            if self.__state == "CLEANUP_FAILED":
                raise ManagedConnectionCleanupFailed(
                    "Connection cleanup remains uncertain"
                )
            self._require_open()
            self.__owner._verify_schema(
                self,
                self.__token,
                transaction,
                authority=self.__authority,
            )

    def _verify_schema_sql(self):
        raw = self.__connection
        if raw is None or not raw.in_transaction:
            raise ManagedConnectionError("Write transaction is not active")
        has_intent = verify_main_schema(raw)
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite transaction ended unexpectedly")

        return has_intent

    def _peer_operation(self, transaction, peer, *, operation):
        self._require_context()
        with self.__mutex:
            return self.__owner._peer_operation(
                self, self.__token, transaction, peer,
                operation=operation, authority=self.__authority
            )

    def _enroll_peer_sql(self, peer):
        raw = self.__connection
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite write transaction unexpectedly absent")
        cursor = raw.cursor()
        try:
            cursor.execute(ENROLL_PEER, (peer,))
            changed = cursor.rowcount
        finally:
            cursor.close()
        if changed not in (0, 1) or not raw.in_transaction:
            raise ManagedConnectionError("Unexpected peer enrollment outcome")
        return changed == 1

    def _trust_snapshot_sql(self, peer):
        raw = self.__connection
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite write transaction unexpectedly absent")
        cursor = raw.cursor()
        try:
            cursor.execute(TRUST_SNAPSHOT, (peer,))
            row = cursor.fetchone()
            if row is not None and cursor.fetchone() is not None:
                raise ManagedConnectionError("Duplicate trust records")
        finally:
            cursor.close()
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite transaction ended during trust lookup")
        if row is None:
            return None
        revision, trusted, exhausted = row
        if (
            any(type(value) is not int for value in row)
            or not 1 <= revision <= 2**63 - 1
            or trusted not in (0, 1)
            or exhausted not in (0, 1)
            or (trusted and exhausted)
        ):
            raise ManagedConnectionError("Invalid stored trust record")
        return revision, trusted, exhausted

    def _update_trust_sql(self, peer, *, restore):
        row = self._trust_snapshot_sql(peer)
        db = self.__connection
        with closing(db.execute(
            "SELECT 1 FROM main.sqlite_schema WHERE name='session' COLLATE NOCASE"
        )) as cursor:
            sessions = cursor.fetchone() is not None
        if sessions:
            verify_main_schema(db, require_sessions=True)
        result = update_trust(self.__connection, peer, row, restore=restore, max_revision=2**63 - 1)
        if sessions and not restore:
            db.execute(
                "UPDATE main.session SET state='REVOKED' WHERE peer=? AND state='ACTIVE'",
                (peer,),
            ).close()
        if not db.in_transaction:
            raise ManagedConnectionError("SQLite transaction ended during trust update")
        return result

    def _finish_write(self, transaction, *, commit):
        self._require_context()
        with self.__mutex:
            self.__owner._finish_write(
                self, self.__token, transaction, commit=commit, authority=self.__authority
            )

    def _begin_immediate(self):
        raw = self.__connection
        if raw.in_transaction:
            raise ManagedConnectionError("SQLite transaction already active")
        cursor = raw.cursor()
        try:
            try:
                cursor.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                code = getattr(exc, "sqlite_errorcode", 0)
                if code & 0xff in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and not raw.in_transaction:
                    return exc
                raise
        finally:
            cursor.close()
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite write transaction did not begin")
        return None

    def _rollback_sql(self):
        self._finish_sql(commit=False)

    def _commit_sql(self):
        self._finish_sql(commit=True)

    def _finish_sql(self, *, commit):
        raw = self.__connection
        if not raw.in_transaction:
            raise ManagedConnectionError("SQLite transaction unexpectedly absent")
        cursor = raw.cursor()
        try:
            cursor.execute("COMMIT" if commit else "ROLLBACK")
        finally:
            cursor.close()
        if raw.in_transaction:
            raise ManagedConnectionError("SQLite transaction did not end")

    def _reserve_transaction(self):
        self._require_context()
        with self.__mutex:
            if self.__state != "OPEN":
                raise ManagedConnectionError("Connection is not open")
            return self.__owner._reserve_transaction(
                self, self.__token, authority=self.__authority
            )

    def _issue_transaction_token(self, reservation):
        self._require_context()
        with self.__mutex:
            self.__owner._change_pre_sql_token(
                self, self.__token, reservation, issue=True, authority=self.__authority
            )

    def _retire_pre_sql_transaction(self, reservation):
        self._require_context()
        with self.__mutex:
            self.__owner._change_pre_sql_token(
                self, self.__token, reservation, issue=False, authority=self.__authority
            )

    def _cancel_transaction_reservation(self, reservation):
        self._require_context()
        with self.__mutex:
            self.__owner._cancel_transaction_reservation(
                self, self.__token, reservation, authority=self.__authority
            )

    def _retire_token(self):

        if self.__token is None:
            return

        try:
            self.__owner.finish_connection_operation(
                self,
                self.__token,
                authority=self.__authority,
            )

        except BaseException as exc:
            self.__state = "CLEANUP_FAILED"

            raise ManagedConnectionCleanupFailed(
                "Connection token retirement failed"
            ) from exc

        self.__token = None

    def _close_resource(self):

        if self.__connection is None:
            return

        try:
            self.__connection.close()

        except BaseException as exc:
            self.__state = "CLEANUP_FAILED"

            raise ManagedConnectionCleanupFailed(
                "SQLite connection closure failed"
            ) from exc

        self.__connection = None

    def _fail_closed(self, *, permit=None):

        self.__state = "CLEANUP_FAILED"

        self.__owner.mark_managed_resource_failure(
            self,
            authority=self.__authority,
            **({"permit": permit} if permit is not None else {}),
        )

        self.__retained = True

    def _release_retention(self):

        if not self.__retained:
            return

        self.__owner.release_connection_retention(
            self,
            authority=self.__authority,
        )

        self.__retained = False

    def _cleanup(self, *, permit=None):

        previous_state = self.__state

        if (
            self.__connection is None
            and self.__token is None
            and not self.__retained
        ):
            self.__state = "CLOSED"
            return

        with self.__owner._mutex:

            entered = False

            try:
                with self.__owner.connection_cleanup(
                    resource=self,
                    authority=self.__authority,
                    **({"permit": permit} if permit is not None else {}),
                ):
                    entered = True
                    self.__state = "CLOSING"

                    self._close_resource()
                    self._retire_token()
                    self._release_retention()

            except NestedConnectionCleanupBusy:

                if (
                    not entered
                    and previous_state == "OPEN"
                ):
                    self.__state = previous_state
                else:
                    self._fail_closed(permit=permit)

                raise

            except BaseException:

                self._fail_closed(permit=permit)
                raise

            self.__state = "CLOSED"

    def open(self):

        self._require_context()

        with self.__mutex:

            if self.__state != "NEW":
                raise ManagedConnectionError(
                    "Connection cannot be reopened"
                )

            self.__state = "OPENING"

            try:
                with self.__owner._managed_acquisition(
                    self, authority=self.__authority
                ) as permit:
                    try:
                        self.__owner.retain_connection(
                            self,
                            authority=self.__authority,
                            permit=permit,
                        )

                        self.__retained = True

                        self.__token = (
                            self.__owner.begin_connection_operation(
                                self,
                                authority=self.__authority,
                                permit=permit,
                            )
                        )

                    except BaseException:
                        self._fail_closed(permit=permit)
                        raise

                    try:
                        self.__connection = sqlite3.connect(
                            self.__owner.database_path.as_uri()
                            + "?mode=rw",
                            uri=True,
                            isolation_level=None,
                            timeout=5,
                            check_same_thread=True,
                        )

                    except BaseException:
                        self._fail_closed(permit=permit)
                        raise

                    try:
                        self.__owner.require_connection_operation(
                            self,
                            self.__token,
                            authority=self.__authority,
                            permit=permit,
                        )

                        for statement in (
                            "PRAGMA foreign_keys=ON",
                            "PRAGMA synchronous=FULL",
                        ):
                            cursor = self.__connection.execute(
                                statement
                            )

                            cursor.close()

                        for statement, expected in (
                            ("PRAGMA foreign_keys", 1),
                            ("PRAGMA synchronous", 2),
                        ):
                            cursor = self.__connection.execute(
                                statement
                            )

                            try:
                                actual = cursor.fetchone()
                            finally:
                                cursor.close()

                            if actual != (expected,):
                                raise ManagedConnectionError(
                                    "SQLite configuration verification "
                                    "failed: " + statement
                                )

                        self.__owner.require_connection_operation(
                            self,
                            self.__token,
                            authority=self.__authority,
                            permit=permit,
                            final=True,
                        )

                        self.__state = "OPEN"

                    except BaseException:
                        self._cleanup(permit=permit)
                        raise
            except BaseException:
                if self.__state == "OPENING":
                    self.__state = "CLOSED"
                raise

    def close(self):

        self._require_context()

        with self.__mutex:

            if self.__state == "CLOSED":
                return

            if self.__state in ("OPENING", "CLOSING"):
                raise ManagedConnectionError(
                    "Reentrant connection lifecycle operation"
                )

            if self.__state == "CLEANUP_FAILED":
                raise ManagedConnectionCleanupFailed(
                    "Connection cleanup remains uncertain"
                )

            self._cleanup()
