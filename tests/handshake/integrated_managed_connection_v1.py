"""Managed SQLite connection lifecycle primitive.

Linux host research only.

No public SQL or cursor interface is provided yet.
This module does not authorize coordinator integration
or automatic orphan recovery.

Cooperating-caller API boundary, not a Python sandbox.
"""

import os
import sqlite3
import threading

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_operation_lifecycle_v1 import (
    OperationKind,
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


class ManagedConnection:

    def __init__(self, owner, *, authority):

        if type(owner) is not DatabaseOwnership:
            raise TypeError(
                "DatabaseOwnership required"
            )

        if authority is None:
            raise ValueError(
                "Managed authority required"
            )

        self.__owner = owner
        self.__authority = authority

        self.__pid = os.getpid()
        self.__thread = threading.current_thread()

        self.__mutex = threading.RLock()

        self.__state = "NEW"
        self.__token = None
        self.__connection = None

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

        self.__owner.require_operation(
            self.__token,
            authority=self.__authority,
        )

    def require_open(self):

        self._require_context()

        with self.__mutex:
            self._require_open()

    def _retire_token(self):

        if self.__token is None:
            return

        try:
            self.__owner.finish_operation(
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

    def _cleanup(self):

        self.__state = "CLOSING"

        if (
            self.__connection is None
            and self.__token is None
        ):
            self.__state = "CLOSED"
            return

        try:
            with self.__owner.connection_cleanup(
                authority=self.__authority,
            ):
                self._close_resource()
                self._retire_token()

        except BaseException:
            self.__state = "CLEANUP_FAILED"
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
                self.__owner.require_held(
                    authority=self.__authority,
                )

                self.__token = self.__owner.begin_operation(
                    OperationKind.CONNECTION,
                    authority=self.__authority,
                )

                self.__connection = sqlite3.connect(
                    str(self.__owner.database_path),
                    isolation_level=None,
                    timeout=5,
                    check_same_thread=True,
                )

                self.__owner.require_operation(
                    self.__token,
                    authority=self.__authority,
                )

                for statement in (
                    "PRAGMA foreign_keys=ON",
                    "PRAGMA synchronous=FULL",
                ):
                    cursor = self.__connection.execute(
                        statement
                    )

                    cursor.close()

                self.__owner.require_operation(
                    self.__token,
                    authority=self.__authority,
                )

                self.__state = "OPEN"

            except BaseException:
                self._cleanup()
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
