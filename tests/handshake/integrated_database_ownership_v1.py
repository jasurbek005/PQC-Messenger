"""Database identity binding for Linux ownership research.

Requires a controlled private database directory.
Not integrated with SQLite stores or coordinators.
Not an orphan recovery authorization mechanism.
"""

import os
import stat
from pathlib import Path
from weakref import WeakSet
from integrated_v1 import ContextIdentity, require_revision
from integrated_trust_sql_v1 import TrustOperation
from functools import wraps
from contextlib import contextmanager
from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
    OperationToken,
)
from threading import RLock

from integrated_fork_isolation_v1 import (
    register_owner,
    release_retention,
    retain_owner,
    unregister_owner,
)

from integrated_ownership_v1 import (
    OwnershipCleanupFailed,
    OwnershipInvalid,
    ProcessOwnership,
)


def _serialized(method):
    """Serialize database lifecycle calls after PID validation."""

    @wraps(method)
    def guarded(self, *args, authority=None, **kwargs):
        self._require_process()

        with self._mutex:
            self._require_authority(authority)
            return method(self, *args, **kwargs)

    return guarded


class NestedConnectionCleanupBusy(LifecycleBusy):
    """Cleanup rejected before resource mutation."""


class DatabaseOwnership:
    """Single-use database ownership boundary.

    Supports cooperating Linux processes only.
    Controlled Python fork is supported at quiescent
    lifecycle boundaries only. Concurrent fork and lifecycle
    activity, native fork, and inherited SQLite connections
    are unsupported.

    Public lifecycle calls are serialized. The private
    process owner requires database-owned authority for
    delegated lifecycle operations.
    Operation tokens require cooperating resource cleanup.

    Managed database owners require their exact runtime
    authority for lifecycle operations. Standalone owners
    use None. This is a cooperating-caller API boundary,
    not a sandbox against arbitrary Python execution.
    """

    def __init__(self, database_path, *, authority=None):
        raw = os.fspath(database_path)

        if type(raw) is not str:
            raise OwnershipInvalid(
                "String database path required"
            )

        path = Path(raw)

        if not path.is_absolute():
            raise OwnershipInvalid(
                "Absolute database path required"
            )

        if raw != str(path) or ".." in path.parts:
            raise OwnershipInvalid(
                "Noncanonical database path"
            )

        if path.name.endswith(
            (".owner.lock", "-wal", "-shm", "-journal")
        ):
            raise OwnershipInvalid(
                "Reserved database filename"
            )

        self._path = path
        self._directory = path.parent

        self._lock_path = path.with_name(
            path.name + ".owner.lock"
        )

        self.__authority = authority
        self.__owner_authority = object()

        self._owner = ProcessOwnership(
            self._lock_path,
            authority=self.__owner_authority,
        )

        self._pid = os.getpid()
        self._state = "NEW"
        self._directory_identity = None
        self._database_identity = None
        self._database_fd = None
        self._mutex = RLock()
        self.__cleanup_in_progress = False
        self.__cleanup_resource = None
        self.__retained_connections = {}
        self.__transaction_reservations = {}
        self.__startup_closed = False
        self.__startup_reports = set()
        self.__startup_transaction = None
        self.__transaction_tokens = {}
        self.__write_transactions = {}
        self.__transaction_transition = False
        self.__uncertain_transactions = set()
        # A lower issuer can create a token and raise before returning it.
        # Only tokens actually returned by the generic API belong to that API.
        self.__generic_transactions = WeakSet()
        self.__connection_tokens = {}
        self.__acquisition_resource = None
        self.__acquisition_phase = None
        self.__acquisition_permit = None
        self.__acquisition_step_busy = False

        register_owner(self)

    @property
    def state(self):
        return self._state

    @property
    def database_path(self):
        return self._path

    @property
    def lock_path(self):
        return self._lock_path

    def _require_authority(self, authority):
        if authority is not self.__authority:
            raise OwnershipInvalid(
                "Database owner authority mismatch"
            )

    def _require_process(self):
        if os.getpid() != self._pid:
            raise OwnershipInvalid(
                "Process identity mismatch"
            )

    def _isolate_after_fork(self):
        """Discard inherited database descriptor in child."""

        if os.getpid() == self._pid:
            raise OwnershipInvalid(
                "Fork isolation requires child process"
            )

        if self._state == "CLEANUP_FAILED":
            raise OwnershipCleanupFailed(
                "Inherited database cleanup is uncertain"
            )

        if (
            self.__retained_connections
            or self.__connection_tokens
            or self.__cleanup_in_progress
            or self.__cleanup_resource is not None
            or self.__acquisition_resource is not None
            or self.__acquisition_phase is not None
            or self.__acquisition_permit is not None
        ):
            raise OwnershipCleanupFailed(
                "Inherited managed resources are unsupported"
            )

        fd = self._database_fd

        self._database_fd = None
        self._database_identity = None
        self._directory_identity = None
        self._state = "INVALID"

        if fd is not None:
            os.close(fd)

        # ProcessOwnership is isolated independently
        # by the shared fork registry.

    def _close_database_descriptor_once(self, fd):
        """Never retry an uncertain descriptor close."""

        if fd is None:
            return

        try:
            os.close(fd)

        except BaseException:
            self._state = "CLEANUP_FAILED"

            with self._owner._mutex:
                self._owner._lifecycle.invalidate()

            raise

    def _close_process_owner(self):
        """Propagate uncertain inner ownership cleanup."""

        try:
            self._owner.close(
                authority=self.__owner_authority
            )

        except BaseException:
            self._state = "CLEANUP_FAILED"
            raise

    @staticmethod
    def _identity(info):
        return (
            info.st_dev,
            info.st_ino,
        )

    def _validate_directory(self):
        if self._directory.resolve(
            strict=True
        ) != self._directory:
            raise OwnershipInvalid(
                "Directory alias rejected"
            )

        info = os.stat(
            self._directory,
            follow_symlinks=False,
        )

        if not stat.S_ISDIR(info.st_mode):
            raise OwnershipInvalid(
                "Database parent is not a directory"
            )

        if info.st_uid != os.geteuid():
            raise OwnershipInvalid(
                "Directory owner mismatch"
            )

        if stat.S_IMODE(info.st_mode) != 0o700:
            raise OwnershipInvalid(
                "Directory permissions must be 0700"
            )

        return self._identity(info)

    @staticmethod
    def _validate_database(info):
        if not stat.S_ISREG(info.st_mode):
            raise OwnershipInvalid(
                "Database must be a regular file"
            )

        if info.st_uid != os.geteuid():
            raise OwnershipInvalid(
                "Database owner mismatch"
            )

        if info.st_nlink != 1:
            raise OwnershipInvalid(
                "Database hardlink count mismatch"
            )

        if stat.S_IMODE(info.st_mode) != 0o600:
            raise OwnershipInvalid(
                "Database permissions must be 0600"
            )

    def _validate_database_identity(self, fd):
        descriptor = os.fstat(fd)

        current = os.stat(
            self._path,
            follow_symlinks=False,
        )

        self._validate_database(descriptor)
        self._validate_database(current)

        identity = self._identity(descriptor)

        if identity != self._identity(current):
            raise OwnershipInvalid(
                "Database identity mismatch"
            )

        if os.get_inheritable(fd):
            raise OwnershipInvalid(
                "Inheritable database descriptor"
            )

        return identity

    @_serialized
    def acquire(self, *, create=False):
        self._require_process()

        if self._state != "NEW":
            raise OwnershipInvalid(
                "Database ownership is single-use"
            )

        if type(create) is not bool:
            raise OwnershipInvalid(
                "Invalid creation policy"
            )

        fd = None

        retain_owner(self)

        try:
            directory = self._validate_directory()

            self._owner.acquire(
                authority=self.__owner_authority
            )

            if self._validate_directory() != directory:
                raise OwnershipInvalid(
                    "Directory identity changed"
                )

            flags = (
                os.O_RDONLY
                | os.O_CLOEXEC
                | os.O_NOFOLLOW
                | os.O_NONBLOCK
            )

            try:
                existing = os.stat(
                    self._path,
                    follow_symlinks=False,
                )
            except FileNotFoundError:
                if not create:
                    raise

                fd = os.open(
                    self._path,
                    flags | os.O_CREAT | os.O_EXCL,
                    0o600,
                )
            else:
                self._validate_database(existing)

                fd = os.open(
                    self._path,
                    flags,
                )

                if self._identity(
                    os.fstat(fd)
                ) != self._identity(existing):
                    raise OwnershipInvalid(
                        "Database changed during open"
                    )

            identity = self._validate_database_identity(
                fd
            )

            self._owner.require_held(
                authority=self.__owner_authority
            )

            if self._validate_directory() != directory:
                raise OwnershipInvalid(
                    "Directory identity changed"
                )

            self._directory_identity = directory
            self._database_identity = identity
            self._database_fd = fd
            self._state = "HELD"

        except BaseException:
            self._state = "INVALID"

            # Database cleanup must succeed before
            # attempting to release the process lock.
            self._close_database_descriptor_once(fd)

            self._close_process_owner()

            release_retention(self)

            raise

    @_serialized
    def require_held(self):
        self._reject_active_acquisition()
        self._require_held_internal()

    def _require_held_internal(self):
        self._require_process()

        if self.__cleanup_in_progress:
            raise LifecycleBusy(
                "Connection cleanup in progress"
            )

        if (
            self._state != "HELD"
            or self._database_fd is None
            or self._database_identity is None
            or self._directory_identity is None
        ):
            raise OwnershipInvalid(
                "Database ownership is not held"
            )

        try:
            self._owner.require_held(
                authority=self.__owner_authority
            )

            if (
                self._validate_directory()
                != self._directory_identity
            ):
                raise OwnershipInvalid(
                    "Directory identity changed"
                )

            if (
                self._validate_database_identity(
                    self._database_fd
                )
                != self._database_identity
            ):
                raise OwnershipInvalid(
                    "Database identity changed"
                )

        except BaseException:
            self._state = "INVALID"

            with self._owner._mutex:
                self._owner._lifecycle.invalidate()

            raise

    @property
    def active_count(self):
        self._require_process()

        with self._mutex:
            return self._owner.active_count

    @property
    def retained_connection_count(self):
        """Read-only retained resource count."""

        self._require_process()

        with self._mutex:
            return len(self.__retained_connections)

    def _reject_active_acquisition(self):
        """Reject external operations during acquisition."""
        self._require_process()

        if (
            self.__transaction_transition
            or self.__acquisition_resource is not None
            or self.__acquisition_phase is not None
            or self.__acquisition_permit is not None
        ):
            raise LifecycleBusy(
                "Managed acquisition in progress"
            )

    def _require_acquisition_permit(
        self, resource, permit, phase
    ):
        """Verify exact acquisition capability and phase."""

        self._require_process()

        if (
            permit is None
            or self.__acquisition_permit is not permit
            or self.__acquisition_resource is not resource
            or self.__acquisition_phase != phase
        ):
            raise OwnershipInvalid(
                "Acquisition authorization mismatch"
            )

    def _advance_acquisition_phase(
        self, resource, permit, expected, target
    ):
        """Advance only along an authorized phase edge."""

        self._require_acquisition_permit(
            resource, permit, expected
        )

        allowed = {
            "VALIDATING": ("RETAINING",),
            "RETAINING": ("ISSUING",),
            "ISSUING": ("INITIALIZING",),
            "INITIALIZING": ("VERIFYING", "CLEANING"),
            "VERIFYING": ("PUBLISHING", "CLEANING"),
        }

        if target not in allowed.get(expected, ()):
            raise OwnershipInvalid(
                "Invalid acquisition phase transition"
            )

        self.__acquisition_phase = target

    @contextmanager
    def _managed_acquisition(self, resource, *, authority):
        self._require_process()
        with self._mutex:
            self._require_authority(authority)
            self._reject_active_acquisition()
            if authority is None:
                raise OwnershipInvalid("Managed authority required")
            if self.__cleanup_in_progress:
                raise LifecycleBusy("Connection cleanup in progress")
            permit = object()
            self.__acquisition_resource = resource
            self.__acquisition_phase = "VALIDATING"
            self.__acquisition_permit = permit
            try:
                self._require_managed_resource(resource)
                self._require_held_internal()
                self._advance_acquisition_phase(
                    resource, permit, "VALIDATING", "RETAINING"
                )
                yield permit
            finally:
                self.__acquisition_permit = None
                self.__acquisition_phase = None
                self.__acquisition_resource = None

    @contextmanager
    def _acquisition_step(self, permit):
        if self.__acquisition_step_busy:
            raise LifecycleBusy("Acquisition step in progress")
        if permit is None:
            yield
            return
        self.__acquisition_step_busy = True
        try:
            yield
        finally:
            self.__acquisition_step_busy = False

    def _authorize_acquisition_step(self, resource, permit, phase, target):
        if permit is None:
            self._reject_active_acquisition()
        else:
            self._require_acquisition_permit(resource, permit, phase)

    def _commit_acquisition_step(self, resource, permit, phase, target):
        if permit is not None:
            self._advance_acquisition_phase(resource, permit, phase, target)

    def _require_managed_resource(self, resource):
        """Verify exact resource type and owner binding."""

        # Local import avoids module initialization cycle.
        from integrated_managed_connection_v1 import (
            ManagedConnection,
        )

        if type(resource) is not ManagedConnection:
            raise OwnershipInvalid(
                "Exact managed connection required"
            )

        ManagedConnection._require_resource_binding(
            resource,
            self,
            self.__authority,
        )

    @_serialized
    def retain_connection(self, resource, *, permit=None):
        """Retain an exact managed resource before acquisition."""

        with self._acquisition_step(permit):
            if self.__authority is None:
                raise OwnershipInvalid(
                    "Managed retention authority required"
                )

            self._authorize_acquisition_step(resource, permit, "RETAINING", "ISSUING")
            self._require_held_internal()

            self._require_managed_resource(resource)

            resource._require_retention_admission()

            key = id(resource)

            if key in self.__retained_connections:
                raise OwnershipInvalid(
                    "Managed resource already retained"
                )

            self._commit_acquisition_step(resource, permit, "RETAINING", "ISSUING")
            self.__retained_connections[key] = resource

    @_serialized
    def release_connection_retention(self, resource):
        """Release exact resource inside verified cleanup."""

        if self.__authority is None:
            raise OwnershipInvalid(
                "Managed retention authority required"
            )

        if not self.__cleanup_in_progress:
            raise OwnershipInvalid(
                "Managed cleanup boundary required"
            )

        self._require_managed_resource(resource)

        key = id(resource)

        if (
            key not in self.__retained_connections
            or self.__retained_connections[key] is not resource
        ):
            raise OwnershipInvalid(
                "Managed resource identity mismatch"
            )

        if self.__cleanup_resource is not resource:
            raise OwnershipInvalid(
                "Cleanup resource binding mismatch"
            )

        if key in self.__connection_tokens:
            raise OwnershipInvalid(
                "Managed connection token remains bound"
            )

        resource._require_retention_release()

        del self.__retained_connections[key]

    def _require_retained_resource(self, resource):
        self._require_managed_resource(resource)

        key = id(resource)

        if self.__retained_connections.get(key) is not resource:
            raise OwnershipInvalid(
                "Managed resource is not retained"
            )

        return key

    def _require_connection_token(self, resource, token):
        key = self._require_retained_resource(resource)

        if (
            key not in self.__connection_tokens
            or self.__connection_tokens[key] is not token
        ):
            raise OwnershipInvalid(
                "Connection token binding mismatch"
            )

        return key

    @_serialized
    def _reserve_transaction(self, connection, token):
        """Reserve one pre-SQL transaction slot on a retained connection."""
        self.require_connection_operation(
            connection, token, authority=self.__authority
        )
        key = id(connection)
        if key in self.__transaction_reservations:
            raise LifecycleBusy("Connection already has a transaction reservation")

        if self.__startup_transaction is None:
            self.__startup_closed = True
        reservation = object()
        self.__transaction_reservations[key] = reservation
        return reservation

    @_serialized
    def _cancel_transaction_reservation(self, connection, token, reservation):
        """Cancel an exact reservation before token issuance or SQL."""
        key = self._require_transaction_parent(connection, token, draining=True)
        if key in self.__uncertain_transactions:
            raise OwnershipInvalid("Transaction token outcome is uncertain")
        if (
            key not in self.__transaction_reservations
            or self.__transaction_reservations[key] is not reservation
        ):
            raise OwnershipInvalid("Transaction reservation mismatch")
        if key in self.__transaction_tokens:
            raise LifecycleBusy("Transaction token already issued")
        del self.__transaction_reservations[key]

    def _require_transaction_parent(self, connection, token, *, draining):
        self._reject_active_acquisition()
        if draining and self._state == "CLEANUP_FAILED":
            if self.__cleanup_in_progress:
                raise LifecycleBusy("Connection cleanup in progress")
            return self._require_connection_token(connection, token)
        self.require_connection_operation(
            connection, token, authority=self.__authority
        )
        return id(connection)

    @_serialized
    def _change_pre_sql_token(self, connection, token, reservation, *, issue):
        """Lease or retire a transaction token before the first SQLite effect."""
        key = self._require_transaction_parent(connection, token, draining=not issue)
        if key not in self.__transaction_reservations or (
            self.__transaction_reservations[key] is not reservation
        ):
            raise OwnershipInvalid("Transaction reservation mismatch")
        if key in self.__uncertain_transactions:
            raise OwnershipInvalid("Transaction token outcome is uncertain")
        if key in self.__write_transactions:
            raise LifecycleBusy("Write transaction has entered its SQL phase")
        already_issued = key in self.__transaction_tokens
        if (issue and already_issued) or (not issue and not already_issued):
            raise OwnershipInvalid("Unexpected transaction token state")
        self.__transaction_transition = True
        try:
            if issue:
                issued = self._owner.begin_operation(
                    OperationKind.TRANSACTION, authority=self.__owner_authority
                )
                self.__transaction_tokens[key] = issued
            else:
                self._owner.finish_operation(
                    self.__transaction_tokens[key], authority=self.__owner_authority
                )
                del self.__transaction_tokens[key]
                del self.__transaction_reservations[key]
        except BaseException:
            self._invalidate_transaction(key)
            raise
        finally:
            self.__transaction_transition = False

    def _invalidate_transaction(self, key):
        self.__uncertain_transactions.add(key)
        self._state = "CLEANUP_FAILED"
        with self._owner._mutex:
            self._owner._lifecycle.invalidate()

    def _finish_write_binding(self, key):
        self._owner.finish_operation(
            self.__transaction_tokens[key], authority=self.__owner_authority
        )
        del self.__transaction_tokens[key]
        del self.__write_transactions[key]
        del self.__transaction_reservations[key]

    @_serialized
    def _restart_recovery(self, connection, token, transaction, request):
        """Hold ownership through verified completion, before ordinary admission."""
        self.require_connection_operation(connection, token, authority=self.__authority)
        if (self.__startup_closed or self.__startup_transaction is not None
                or len(self.__retained_connections) != 1 or self.active_count != 1
                or self.__transaction_reservations):
            raise LifecycleBusy("Restart recovery requires an unused exclusive owner")
        # A caller cannot withdraw a durable report by omitting it on a later call.
        local, inspect, abort, reported = request
        self.__startup_reports.update((local, item) for item in reported)
        protected = frozenset(item for identity, item in self.__startup_reports if identity == local)
        if protected & abort:
            raise ValueError("Previously reported durable under this owner")
        request = (local, inspect, abort, reported, protected)
        self.__startup_transaction = transaction
        try:
            self._begin_write(connection, token, transaction, authority=self.__authority)
            try:
                key = self._require_write_binding(connection, token, transaction, draining=False)
                self.__transaction_transition = True
                try:
                    self._owner.require_operation(
                        self.__transaction_tokens[key], authority=self.__owner_authority
                    )
                    result = connection._restart_recovery_sql(request)
                finally:
                    self.__transaction_transition = False
            except BaseException:
                transaction.rollback()
                raise
            transaction.commit()
            return result
        finally:
            self.__startup_transaction = None

    @_serialized
    def _begin_write(self, connection, token, transaction):
        reservation = self._reserve_transaction(
            connection, token, authority=self.__authority
        )
        try:
            self._change_pre_sql_token(
                connection, token, reservation, issue=True, authority=self.__authority
            )
        except BaseException:
            key = id(connection)
            if key not in self.__uncertain_transactions and key not in self.__transaction_tokens:
                del self.__transaction_reservations[key]
            raise

        key = id(connection)
        self.__transaction_transition = True
        try:
            self.__write_transactions[key] = transaction
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            busy = connection._begin_immediate()
            if busy is not None:
                self._finish_write_binding(key)
        except BaseException:
            self._invalidate_transaction(key)
            raise
        finally:
            self.__transaction_transition = False
        if busy is not None:
            raise busy

    def _require_write_binding(self, connection, token, transaction, *, draining):
        key = self._require_transaction_parent(connection, token, draining=draining)
        if key in self.__uncertain_transactions:
            raise OwnershipInvalid("Write transaction outcome is uncertain")
        if key not in self.__write_transactions or self.__write_transactions[key] is not transaction:
            raise OwnershipInvalid("Write transaction binding mismatch")
        return key

    @_serialized
    def _initialize_schema(self, connection, token, transaction, journal_mode, with_intent, with_sessions):
        key = self._require_write_binding(connection, token, transaction, draining=False)
        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            return connection._initialize_schema_sql(journal_mode, with_intent, with_sessions)
        finally:
            self.__transaction_transition = False

    @_serialized
    def _coordinator_check(self, connection, token, transaction, context, revision, retiring):
        key = self._require_write_binding(connection, token, transaction, draining=False)
        if context is not None:
            context = self._canonical_replay_context(context)
            require_revision(revision)
        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            return connection._coordinator_check_sql(context, revision, retiring)
        finally:
            self.__transaction_transition = False

    @_serialized
    def _recover_session(self, connection, token, transaction, action, binding, reported):
        key = self._require_write_binding(connection, token, transaction, draining=False)
        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            return connection._recover_session_sql(action, binding, reported)
        finally:
            self.__transaction_transition = False

    @_serialized
    def _message_step(self, connection, token, transaction, item, action, data, expected):
        key = self._require_write_binding(connection, token, transaction, draining=False)
        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            return connection._message_sql(item, action, data, expected)
        finally:
            self.__transaction_transition = False

    @_serialized
    def _install_session(self, connection, token, transaction, request):
        key = self._require_write_binding(connection, token, transaction, draining=False)
        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            return connection._install_session_sql(request)
        finally:
            self.__transaction_transition = False

    @_serialized
    def _verify_schema(self, connection, token, transaction):
        with self._verified_schema_scope(connection, token, transaction):
            pass

    @staticmethod
    def _canonical_replay_context(context):
        if type(context) is not ContextIdentity:
            raise ValueError("Expected canonical ContextIdentity")
        return ContextIdentity(
            context.role, context.local_identity, context.peer_identity, context.handshake_id
        )

    @_serialized
    def _reserve_replay(self, connection, token, transaction, context, revision):
        canonical = self._canonical_replay_context(context)
        require_revision(revision)
        with self._verified_schema_scope(connection, token, transaction):
            return connection._reserve_replay_sql(canonical, revision)

    @contextmanager
    def _intent_scope(self, connection, token, transaction, binding):
        from integrated_activation_v1 import InstallationBinding
        from integrated_schema_policy_v1 import SchemaVerificationError

        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid installation binding")
        canonical = InstallationBinding(
            self._canonical_replay_context(binding.context), binding.installation_id,
            binding.th5, binding.generation, binding.revision
        )
        with self._verified_schema_scope(connection, token, transaction) as has_intent:
            if not has_intent:
                raise SchemaVerificationError("PARTIAL_SCHEMA", "intent", "Initialize intent first")
            yield canonical

    @_serialized
    def _prepare_intent(self, connection, token, transaction, binding):
        with self._intent_scope(connection, token, transaction, binding) as canonical:
            return connection._prepare_intent_sql(canonical)

    @_serialized
    def _acquire_fence(self, connection, token, transaction, binding):
        with self._intent_scope(connection, token, transaction, binding) as canonical:
            return connection._acquire_fence_sql(canonical)

    @_serialized
    def _abort_reservation(self, connection, token, transaction, context, revision):
        canonical = self._canonical_replay_context(context)
        require_revision(revision)
        with self._verified_schema_scope(connection, token, transaction) as has_intent:
            return connection._abort_reservation_sql(canonical, revision, has_intent)

    @_serialized
    def _replay_state(self, connection, token, transaction, context):
        key = self._canonical_replay_context(context).replay_key
        with self._verified_schema_scope(connection, token, transaction):
            return connection._replay_state_sql(key)

    @_serialized
    def _pending_count(self, connection, token, transaction):
        with self._verified_schema_scope(connection, token, transaction):
            return connection._pending_count_sql()

    @contextmanager
    def _verified_schema_scope(self, connection, token, transaction):
        from integrated_schema_policy_v1 import SchemaVerificationError

        key = self._require_write_binding(connection, token, transaction, draining=False)
        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            has_intent = connection._verify_schema_sql()
            yield has_intent
        except SchemaVerificationError:
            raise
        except BaseException:
            self._invalidate_transaction(key)
            raise
        finally:
            self.__transaction_transition = False

    @_serialized
    def _peer_operation(self, connection, token, transaction, peer, *, operation):
        key = self._require_write_binding(connection, token, transaction, draining=False)
        if type(operation) is not TrustOperation:
            raise ValueError("Invalid trust operation")
        if type(peer) is not bytes or len(peer) != 1984:
            raise ValueError("Peer identity must be exactly 1984 bytes")

        self.__transaction_transition = True
        try:
            self._owner.require_operation(
                self.__transaction_tokens[key], authority=self.__owner_authority
            )
            if operation is TrustOperation.SNAPSHOT:
                return connection._trust_snapshot_sql(peer)
            if operation is TrustOperation.ENROLL:
                return connection._enroll_peer_sql(peer)
            return connection._update_trust_sql(peer, restore=operation is TrustOperation.RETRUST)
        except BaseException:
            self._invalidate_transaction(key)
            raise
        finally:
            self.__transaction_transition = False

    @_serialized
    def _finish_write(self, connection, token, transaction, *, commit):
        key = self._require_write_binding(connection, token, transaction, draining=not commit)
        self.__transaction_transition = True
        try:
            if self._state == "HELD":
                self._owner.require_operation(
                    self.__transaction_tokens[key], authority=self.__owner_authority
                )
            if commit:
                connection._commit_sql()
            else:
                connection._rollback_sql()
            self._finish_write_binding(key)
        except BaseException:
            self._invalidate_transaction(key)
            raise
        finally:
            self.__transaction_transition = False

    def _reject_bound_token(self, token):
        if (
            type(token) is OperationToken
            and token.kind is OperationKind.TRANSACTION
            and (
                self.__transaction_transition
                or self.__uncertain_transactions
                or any(bound is token for bound in self.__transaction_tokens.values())
            )
            and token not in self.__generic_transactions
        ):
            raise OwnershipInvalid("Transaction token requires managed API")
        if any(
            current is token
            for current in self.__connection_tokens.values()
        ):
            raise OwnershipInvalid(
                "Resource-bound token requires managed API"
            )

    @_serialized
    def begin_connection_operation(self, resource, *, permit=None):
        """Create a token bound to an exact retained resource."""
        with self._acquisition_step(permit):
            from integrated_managed_connection_v1 import (
                ManagedConnection,
            )

            self._authorize_acquisition_step(resource, permit, "ISSUING", "INITIALIZING")
            self._require_held_internal()

            key = self._require_retained_resource(resource)

            if key in self.__connection_tokens:
                raise OwnershipInvalid(
                    "Managed connection token already bound"
                )

            ManagedConnection._require_token_admission(resource)

            self._commit_acquisition_step(resource, permit, "ISSUING", "INITIALIZING")
            token = self._owner.begin_operation(
                OperationKind.CONNECTION,
                authority=self.__owner_authority,
            )

            if self.__connection_tokens:
                self.__startup_closed = True
            self.__connection_tokens[key] = token

            return token

    @_serialized
    def require_connection_operation(self, resource, token, *, permit=None, final=False):
        """Verify exact managed resource and active token."""
        with self._acquisition_step(permit):
            from integrated_managed_connection_v1 import (
                ManagedConnection,
            )

            self._authorize_acquisition_step(
                resource, permit,
                "VERIFYING" if final else "INITIALIZING",
                "PUBLISHING" if final else "VERIFYING",
            )
            self._require_connection_token(resource, token)

            ManagedConnection._require_token_use(
                resource, token
            )

            self._require_held_internal()

            self._owner.require_operation(
                token,
                authority=self.__owner_authority,
            )
            self._commit_acquisition_step(
                resource, permit,
                "VERIFYING" if final else "INITIALIZING",
                "PUBLISHING" if final else "VERIFYING",
            )

    @_serialized
    def finish_connection_operation(self, resource, token):
        """Retire only the exact token after resource closure."""
        from integrated_managed_connection_v1 import (
            ManagedConnection,
        )

        key = self._require_connection_token(resource, token)

        if (
            not self.__cleanup_in_progress
            or self.__cleanup_resource is not resource
        ):
            raise OwnershipInvalid(
                "Exact connection cleanup boundary required"
            )

        ManagedConnection._require_token_retirement(
            resource, token
        )

        self._owner.finish_operation(
            token,
            authority=self.__owner_authority,
        )

        del self.__connection_tokens[key]

    @_serialized
    def begin_operation(self, kind):
        """Admit work under verified database ownership."""

        self.require_held(
            authority=self.__authority
        )

        self.__startup_closed = True
        token = self._owner.begin_operation(
            kind,
            authority=self.__owner_authority,
        )

        if kind is OperationKind.TRANSACTION:
            self.__generic_transactions.add(token)
        return token

    @_serialized
    def require_operation(self, token):
        """Verify database identity and exact active token."""

        self._reject_bound_token(token)

        self.require_held(
            authority=self.__authority
        )
        self._owner.require_operation(
            token,
            authority=self.__owner_authority,
        )

    @_serialized
    def mark_managed_resource_failure(
        self, resource=None, *, permit=None
    ):
        """Latch uncertain managed resource ownership."""

        with self._acquisition_step(permit):
            if self.__authority is None:
                raise OwnershipInvalid(
                    "Managed failure authority required"
                )

            if permit is None:
                self._reject_active_acquisition()
            else:
                phase = self.__acquisition_phase
                self._require_acquisition_permit(resource, permit, phase)
                if phase not in ("RETAINING", "ISSUING", "INITIALIZING", "VERIFYING", "PUBLISHING", "CLEANING"):
                    raise OwnershipInvalid("Invalid acquisition failure phase")

            if self._state not in (
                "HELD",
                "INVALID",
                "CLEANUP_FAILED",
            ):
                raise OwnershipInvalid(
                    "Managed failure latch is unavailable"
                )

            if resource is not None:
                self._require_managed_resource(resource)
                resource._require_failure_retention()

            if permit is not None:
                self.__acquisition_phase = "FAILED"
            self._state = "CLEANUP_FAILED"

            if resource is not None:
                self.__retained_connections[
                    id(resource)
                ] = resource

            with self._owner._mutex:
                self._owner._lifecycle.invalidate()

    @contextmanager
    def connection_cleanup(
        self, *, resource=None, authority=None, permit=None
    ):
        """Serialize managed cleanup against admission and release.

        Cleanup remains available for other existing
        resources after owner-wide failure.

        This is a cooperating-caller API boundary.
        No automatic failure reset is provided.
        """

        self._require_process()

        with self._mutex:
            self._require_authority(authority)

            if self.__authority is None:
                raise OwnershipInvalid(
                    "Managed cleanup authority required"
                )

            if self.__transaction_transition:
                raise NestedConnectionCleanupBusy("Transaction token transition in progress")
            if permit is None and self.__acquisition_resource is not None:
                raise NestedConnectionCleanupBusy(
                    "Managed acquisition in progress"
                )

            with self._acquisition_step(permit):
                if permit is None:
                    self._reject_active_acquisition()
                else:
                    phase = self.__acquisition_phase
                    self._require_acquisition_permit(resource, permit, phase)
                    if phase not in ("INITIALIZING", "VERIFYING", "PUBLISHING"):
                        raise OwnershipInvalid("Invalid acquisition cleanup phase")

                if self.__cleanup_in_progress:
                    raise NestedConnectionCleanupBusy(
                        "Connection cleanup already in progress"
                    )

                if self._state not in (
                    "HELD",
                    "INVALID",
                    "CLEANUP_FAILED",
                ):
                    raise OwnershipInvalid(
                        "Database cleanup is unavailable"
                    )

                if resource is not None:
                    self._require_managed_resource(resource)

                    if (
                        self.__retained_connections.get(
                            id(resource)
                        ) is not resource
                    ):
                        raise OwnershipInvalid(
                            "Cleanup resource is not retained"
                        )

                    if id(resource) in self.__transaction_reservations:
                        raise NestedConnectionCleanupBusy(
                            "Connection has a transaction reservation"
                        )

                    resource._require_cleanup_admission()

                if permit is not None:
                    from integrated_managed_connection_v1 import ManagedConnection
                    key = self._require_retained_resource(resource)
                    token = self.__connection_tokens.get(key)
                    self._require_connection_token(resource, token)
                    ManagedConnection._require_token_use(resource, token)
                    self.__acquisition_phase = "CLEANING"

                self.__cleanup_in_progress = True
                self.__cleanup_resource = resource

            try:
                yield

            except BaseException:
                # Record failure before releasing the
                # serialization boundary.
                self._state = "CLEANUP_FAILED"

                with self._owner._mutex:
                    self._owner._lifecycle.invalidate()

                raise

            finally:
                self.__cleanup_resource = None
                self.__cleanup_in_progress = False

    @_serialized
    def finish_operation(self, token):
        """Retire an unbound token after resource cleanup."""

        self._reject_active_acquisition()

        self._reject_bound_token(token)

        self._owner.finish_operation(
            token,
            authority=self.__owner_authority,
        )

    @_serialized
    def close(self):
        self._require_process()
        self._reject_active_acquisition()

        if self.__cleanup_in_progress:
            raise LifecycleBusy(
                "Connection cleanup in progress"
            )

        if self._state == "CLOSED":
            return

        if self._state == "CLEANUP_FAILED":
            raise OwnershipCleanupFailed(
                "Previous database cleanup is uncertain"
            )

        if self.__retained_connections:
            raise LifecycleBusy(
                "Managed resources remain retained"
            )

        if self.__connection_tokens:
            raise LifecycleBusy(
                "Managed connection tokens remain bound"
            )

        # Lock order: database -> process -> lifecycle.
        # Seal before closing either descriptor.
        with self._owner._mutex:
            self._owner._lifecycle.seal()

            fd = self._database_fd

            self._database_fd = None
            self._database_identity = None
            self._directory_identity = None
            self._state = "INVALID"

            self._close_database_descriptor_once(fd)

            self._close_process_owner()

            self._state = "CLOSED"

            unregister_owner(self)
