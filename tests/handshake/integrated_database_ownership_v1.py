"""Database identity binding for Linux ownership research.

Requires a controlled private database directory.
Not integrated with SQLite stores or coordinators.
Not an orphan recovery authorization mechanism.
"""

import os
import stat
from pathlib import Path
from functools import wraps
from contextlib import contextmanager
from integrated_operation_lifecycle_v1 import LifecycleBusy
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

    @_serialized
    def begin_operation(self, kind):
        """Admit work under verified database ownership."""

        self.require_held(
            authority=self.__authority
        )

        return self._owner.begin_operation(
            kind,
            authority=self.__owner_authority,
        )

    @_serialized
    def require_operation(self, token):
        """Verify database identity and exact active token."""

        self.require_held(
            authority=self.__authority
        )
        self._owner.require_operation(
            token,
            authority=self.__owner_authority,
        )

    @contextmanager
    def connection_cleanup(self, *, authority=None):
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

            if self.__cleanup_in_progress:
                raise LifecycleBusy(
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

            self.__cleanup_in_progress = True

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
                self.__cleanup_in_progress = False

    @_serialized
    def finish_operation(self, token):
        """Retire a token after verified resource cleanup."""

        self._owner.finish_operation(
            token,
            authority=self.__owner_authority,
        )

    @_serialized
    def close(self):
        self._require_process()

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
