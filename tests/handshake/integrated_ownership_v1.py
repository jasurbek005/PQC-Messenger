"""Linux advisory ownership research primitive.

Not integrated with handshake coordinators.
Not an orphan recovery authorization mechanism.
"""

import errno
import fcntl
import os
import stat
from pathlib import Path

from integrated_fork_isolation_v1 import (
    register_owner,
    unregister_owner,
)


class OwnershipError(RuntimeError):
    """Ownership could not be established or verified."""


class OwnershipBusy(OwnershipError):
    """Another cooperating owner holds the lock."""


class OwnershipInvalid(OwnershipError):
    """Ownership identity or lifecycle is invalid."""


class ProcessOwnership:
    """Single-use Linux exclusive lock primitive.

    Requires a trusted directory and cooperating callers.
    Controlled Python fork is supported at quiescent
    lifecycle boundaries only. Concurrent lifecycle calls,
    native fork, and descriptor duplication are unsupported.
    """

    def __init__(self, lock_path):
        path = Path(lock_path)

        if not path.is_absolute():
            raise OwnershipInvalid(
                "Absolute lock path required"
            )

        self._path = path
        self._pid = os.getpid()
        self._fd = None
        self._identity = None
        self._state = "NEW"

        register_owner(self)

    @property
    def state(self):
        return self._state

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

        fd = self._fd

        self._fd = None
        self._identity = None
        self._state = "INVALID"

        if fd is not None:
            os.close(fd)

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

    def acquire(self):
        self._require_process()

        if self._state != "NEW":
            raise OwnershipInvalid(
                "Ownership object is single-use"
            )

        fd = None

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

            self._identity = after
            self._fd = fd
            self._state = "HELD"

        except BaseException:
            self._state = "INVALID"
            self._fd = None
            self._identity = None

            if fd is not None:
                os.close(fd)

            raise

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
            raise

    def close(self):
        self._require_process()

        if self._state == "CLOSED":
            return

        fd = self._fd

        self._fd = None
        self._identity = None
        self._state = "INVALID"

        if fd is not None:
            os.close(fd)

        self._state = "CLOSED"

        unregister_owner(self)
