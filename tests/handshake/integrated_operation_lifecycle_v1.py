"""Operation lifecycle research primitive.

Not integrated with ownership, SQLite, or coordinators.

All lifecycle transitions must use the same gate.
Concurrent fork and lifecycle activity are unsupported.
"""

import os

from dataclasses import dataclass
from enum import Enum
from threading import RLock


class LifecycleError(RuntimeError):
    """Invalid operation lifecycle transition."""


class LifecycleBusy(LifecycleError):
    """Active operations prevent lifecycle release."""


class OperationKind(Enum):
    WORKER = "WORKER"
    TRANSACTION = "TRANSACTION"
    CONNECTION = "CONNECTION"


@dataclass(frozen=True, eq=False)
class OperationToken:
    kind: OperationKind
    sequence: int
    pid: int


class OperationLifecycle:
    """Single-use operation admission and release gate."""

    def __init__(self):
        self._pid = os.getpid()
        self._mutex = RLock()
        self._state = "NEW"
        self._sequence = 0
        self._active = {}

    def _require_process(self):
        if os.getpid() != self._pid:
            raise LifecycleError(
                "Lifecycle process identity mismatch"
            )

    @property
    def state(self):
        self._require_process()

        with self._mutex:
            return self._state

    @property
    def active_count(self):
        self._require_process()

        with self._mutex:
            return len(self._active)

    def activate(self):
        self._require_process()

        with self._mutex:
            if self._state != "NEW":
                raise LifecycleError(
                    "Lifecycle is single-use"
                )

            self._state = "OPEN"

    def begin(self, kind):
        self._require_process()

        if type(kind) is not OperationKind:
            raise LifecycleError(
                "Invalid operation kind"
            )

        with self._mutex:
            if self._state != "OPEN":
                raise LifecycleError(
                    "Operation admission is closed"
                )

            self._sequence += 1

            token = OperationToken(
                kind=kind,
                sequence=self._sequence,
                pid=self._pid,
            )

            self._active[token.sequence] = token

            return token

    def _require_token(self, token):
        if type(token) is not OperationToken:
            raise LifecycleError(
                "Invalid operation token type"
            )

        if type(token.sequence) is not int:
            raise LifecycleError(
                "Invalid operation sequence"
            )

        if (
            type(token.pid) is not int
            or token.pid != self._pid
        ):
            raise LifecycleError(
                "Operation process mismatch"
            )

        current = self._active.get(
            token.sequence
        )

        if current is not token:
            raise LifecycleError(
                "Operation token is not active"
            )

    def require_active(self, token):
        self._require_process()

        with self._mutex:
            if self._state != "OPEN":
                raise LifecycleError(
                    "Lifecycle is not open"
                )

            self._require_token(token)

    def finish(self, token):
        self._require_process()

        with self._mutex:
            if self._state not in {
                "OPEN",
                "INVALID",
            }:
                raise LifecycleError(
                    "Operation completion is unavailable"
                )

            self._require_token(token)

            del self._active[token.sequence]

    def invalidate(self):
        self._require_process()

        with self._mutex:
            # A sealed lifecycle already denies admission.
            # Preserve its terminal state during cleanup.
            if self._state == "SEALED":
                return

            if self._state not in {
                "NEW",
                "OPEN",
                "INVALID",
            }:
                raise LifecycleError(
                    "Invalid lifecycle invalidation"
                )

            # Existing tokens remain tracked until
            # their resources have been safely drained.
            self._state = "INVALID"

    def seal(self):
        """Atomically stop admission when quiescent."""

        self._require_process()

        with self._mutex:
            if self._state == "SEALED":
                return

            if self._state not in {
                "NEW",
                "OPEN",
                "INVALID",
            }:
                raise LifecycleError(
                    "Lifecycle cannot be sealed"
                )

            if self._active:
                raise LifecycleBusy(
                    "Active operations prevent release"
                )

            self._state = "SEALED"
