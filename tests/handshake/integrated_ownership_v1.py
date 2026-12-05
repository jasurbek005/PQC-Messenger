"""Linux advisory ownership research primitive.

Not integrated with handshake coordinators.
Not an orphan recovery authorization mechanism.
"""

import errno
import fcntl
import os
import stat
from pathlib import Path
from functools import wraps
from threading import RLock

from integrated_operation_lifecycle_v1 import (
    OperationLifecycle,
)

from integrated_fork_isolation_v1 import (
    register_owner,
    release_retention,
    retain_owner,
    unregister_owner,
)


class OwnershipError(RuntimeError):
    """Ownership could not be established or verified."""


class OwnershipBusy(OwnershipError):
    """Another cooperating owner holds the lock."""


class OwnershipInvalid(OwnershipError):
    """Ownership identity or lifecycle is invalid."""


class OwnershipCleanupFailed(OwnershipInvalid):
    """Descriptor cleanup could not be confirmed."""


def _serialized(method):
    """Serialize owner lifecycle calls after PID validation."""

    @wraps(method)
    def guarded(self, *args, authority=None, **kwargs):
        self._require_process()

        with self._mutex:
            self._require_authority(authority)
            return method(self, *args, **kwargs)

    return guarded


class ProcessOwnership:
    """Single-use Linux exclusive lock primitive.

    Requires a trusted directory and cooperating callers.
    Controlled Python fork is supported at quiescent
    lifecycle boundaries only. Concurrent fork and lifecycle
    activity, native fork, and descriptor duplication are
    unsupported.

    Public lifecycle calls are serialized. Operation tokens
    track cooperating callers, not actual resource completion.

    A managed owner requires its exact authority object for
    lifecycle operations. Standalone owners use None.
    This is an API discipline boundary, not protection
    against arbitrary Python code execution.
    """

    def __init__(self, lock_path, *, authority=None):
        path = Path(lock_path)

        if not path.is_absolute():
            raise OwnershipInvalid(
                "Absolute lock path required"
            )

        self._path = path
        self.__authority = authority
        self._pid = os.getpid()
        self._fd = None
        self._identity = None
        self._state = "NEW"
        self._mutex = RLock()
        self._lifecycle = OperationLifecycle()

        register_owner(self)

    @property
    def state(self):
        return self._state

    def _require_authority(self, authority):
        if authority is not self.__authority:
            raise OwnershipInvalid(
                "Process owner authority mismatch"
            )

    def _require_process(self):
        if os.getpid() != self._pid:
            raise OwnershipInvalid(
                "Process identity mismatch"
            )

    def _isolate_after_fork(self):
        """Discard inherited child ownership without unlocking."""

        if os.getpid() == self._pid:
            raise OwnershipInvalid(
                "Fork isolation requires child process"
            )

        if self._state == "CLEANUP_FAILED":
            raise OwnershipCleanupFailed(
                "Inherited descriptor cleanup is uncertain"
            )

        fd = self._fd

        self._fd = None
        self._identity = None
        self._state = "INVALID"

        if fd is not None:
            os.close(fd)

    def _close_descriptor_once(self, fd):
        """Close a descriptor without retrying uncertain cleanup."""

        if fd is None:
            return

        try:
            os.close(fd)

        except BaseException:
            self._state = "CLEANUP_FAILED"

            # Keep retention. The descriptor number
            # must never be reused for cleanup.
            raise

    @staticmethod
    def _validate_file(info):
        if not stat.S_ISREG(info.st_mode):
            raise OwnershipInvalid(
                "Lock must be a regular file"
            )

        if info.st_uid != os.geteuid():
            raise OwnershipInvalid(
                "Lock owner UID mismatch"
            )

        if info.st_nlink != 1:
            raise OwnershipInvalid(
                "Lock hardlink count mismatch"
            )

        if stat.S_IMODE(info.st_mode) != 0o600:
            raise OwnershipInvalid(
                "Lock permissions must be 0600"
            )

    def _validate_identity(self, fd):
        descriptor = os.fstat(fd)
        current = os.stat(
            self._path,
            follow_symlinks=False,
        )

        self._validate_file(descriptor)
        self._validate_file(current)

        identity = (
            descriptor.st_dev,
            descriptor.st_ino,
        )

        if identity != (
            current.st_dev,
            current.st_ino,
        ):
            raise OwnershipInvalid(
                "Lock path identity mismatch"
            )

        return identity

    @_serialized
    def acquire(self):
        self._require_process()

        if self._state != "NEW":
            raise OwnershipInvalid(
                "Ownership object is single-use"
            )

        fd = None

        retain_owner(self)

        try:
            fd = os.open(
                self._path,
                os.O_CREAT
                | os.O_RDWR
                | os.O_CLOEXEC
                | os.O_NOFOLLOW
                | os.O_NONBLOCK,
                0o600,
            )

            before = self._validate_identity(fd)

            if os.get_inheritable(fd):
                raise OwnershipInvalid(
                    "Inheritable lock descriptor"
                )

            try:
                fcntl.flock(
                    fd,
                    fcntl.LOCK_EX | fcntl.LOCK_NB,
                )
            except OSError as exc:
                if exc.errno in (
                    errno.EAGAIN,
                    errno.EACCES,
                ):
                    raise OwnershipBusy(
                        "Exclusive ownership unavailable"
                    ) from exc
                raise

            after = self._validate_identity(fd)

            if before != after:
                raise OwnershipInvalid(
                    "Lock identity changed"
                )

            self._lifecycle.activate()

            self._identity = after
            self._fd = fd
            self._state = "HELD"

        except BaseException:
            self._state = "INVALID"
            self._fd = None
            self._identity = None
            self._lifecycle.invalidate()

            self._close_descriptor_once(fd)

            release_retention(self)

            raise

    @_serialized
    def require_held(self):
        self._require_process()

        if (
            self._state != "HELD"
            or self._fd is None
            or self._identity is None
        ):
            raise OwnershipInvalid(
                "Ownership is not held"
            )

        try:
            current = self._validate_identity(
                self._fd
            )

            if current != self._identity:
                raise OwnershipInvalid(
                    "Ownership identity changed"
                )

            if os.get_inheritable(self._fd):
                raise OwnershipInvalid(
                    "Descriptor became inheritable"
                )

        except BaseException:
            self._state = "INVALID"
            self._lifecycle.invalidate()
            raise

    @property
    def active_count(self):
        self._require_process()

        with self._mutex:
            return self._lifecycle.active_count

    @_serialized
    def begin_operation(self, kind):
        """Admit work only under verified ownership."""

        self.require_held(
            authority=self.__authority
        )

        return self._lifecycle.begin(kind)

    @_serialized
    def require_operation(self, token):
        """Verify both ownership and exact active token."""

        self.require_held(
            authority=self.__authority
        )
        self._lifecycle.require_active(token)

    @_serialized
    def finish_operation(self, token):
        """Retire a token after its resource is safely drained."""

        # Completion remains possible after invalidation.
        self._lifecycle.finish(token)

    @_serialized
    def close(self):
        self._require_process()

        if self._state == "CLOSED":
            return

        if self._state == "CLEANUP_FAILED":
            raise OwnershipCleanupFailed(
                "Previous descriptor cleanup is uncertain"
            )

        # Seal before touching the descriptor. A busy
        # lifecycle must leave ownership unchanged.
        self._lifecycle.seal()

        fd = self._fd

        self._fd = None
        self._identity = None
        self._state = "INVALID"

        self._close_descriptor_once(fd)

        self._state = "CLOSED"

        unregister_owner(self)
