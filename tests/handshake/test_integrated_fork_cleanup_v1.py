"""Managed cleanup fork regression.

Linux research scope only.
"""

import os
import sqlite3
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import integrated_fork_isolation_v1 as isolation

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection

from test_integrated_managed_fork_v1 import (
    fork_child,
    verify_exclusion,
)


def private(obj, name):
    return getattr(
        obj,
        "_" + type(obj).__name__ + "__" + name,
    )


def fd_snapshot():
    result = {}

    for entry in Path("/proc/self/fd").iterdir():
        try:
            result[entry.name] = os.readlink(entry)
        except FileNotFoundError:
            continue

    return result


def registry_snapshot():
    return (
        isolation._registry_mutex,
        set(isolation._owners),
        set(isolation._retained_owners),
    )


class CleanupRuntimeForkTests(unittest.TestCase):

    def run_boundary(self, boundary, acquisition_failure=False):

        baseline_fd = fd_snapshot()
        baseline_registry = registry_snapshot()

        with tempfile.TemporaryDirectory() as directory:

            root = Path(directory).resolve()
            root.chmod(0o700)

            database = root / "cleanup.db"
            authority = object()

            owner = DatabaseOwnership(
                database,
                authority=authority,
            )

            owner.acquire(
                create=True,
                authority=authority,
            )

            resource = ManagedConnection(
                owner,
                authority=authority,
            )

            observations = []
            raw_connections = []

            sentinel = RuntimeError(
                "Injected acquisition verification failure"
            )

            boundaries = {
                "BEFORE_CLOSE": (
                    "_close_resource", False, 1, 1
                ),
                "BEFORE_RETIRE": (
                    "_retire_token", False, 1, 1
                ),
                "BEFORE_RELEASE": (
                    "_release_retention", False, 0, 1
                ),
                "AFTER_RELEASE": (
                    "_release_retention", True, 0, 0
                ),
            }

            method, after, active, retained = boundaries[boundary]

            def snapshot():
                return (
                    owner.state,
                    resource.state,
                    owner.active_count,
                    owner.retained_connection_count,
                    owner._database_fd,
                    owner._owner._fd,
                    private(owner, "acquisition_resource"),
                    private(owner, "acquisition_phase"),
                    private(owner, "acquisition_permit"),
                    private(owner, "acquisition_step_busy"),
                    private(owner, "cleanup_in_progress"),
                    private(owner, "cleanup_resource"),
                    dict(private(owner, "retained_connections")),
                    dict(private(owner, "connection_tokens")),
                    private(resource, "connection"),
                    private(resource, "token"),
                    private(resource, "retained"),
                    fd_snapshot(),
                    registry_snapshot(),
                )

            def observe():

                self.assertEqual(owner.state, "HELD")
                self.assertEqual(resource.state, "CLOSING")

                self.assertEqual(owner.active_count, active)
                self.assertEqual(
                    owner.retained_connection_count,
                    retained,
                )

                self.assertTrue(
                    private(owner, "cleanup_in_progress")
                )

                self.assertIs(
                    private(owner, "cleanup_resource"),
                    resource,
                )

                if acquisition_failure:

                    self.assertEqual(
                        private(owner, "acquisition_phase"),
                        "CLEANING",
                    )

                    self.assertIs(
                        private(owner, "acquisition_resource"),
                        resource,
                    )

                    self.assertIsNotNone(
                        private(owner, "acquisition_permit")
                    )

                else:

                    self.assertIsNone(
                        private(owner, "acquisition_phase")
                    )

                    self.assertIsNone(
                        private(owner, "acquisition_permit")
                    )

                raw = raw_connections[0]

                if boundary == "BEFORE_CLOSE":

                    self.assertIs(
                        private(resource, "connection"),
                        raw,
                    )

                    cursor = raw.execute("SELECT 42")

                    try:
                        self.assertEqual(
                            cursor.fetchone(), (42,)
                        )
                    finally:
                        cursor.close()

                else:

                    self.assertIsNone(
                        private(resource, "connection")
                    )

                    with self.assertRaises(
                        sqlite3.ProgrammingError
                    ):
                        raw.execute("SELECT 42")

                if active:
                    self.assertIsNotNone(
                        private(resource, "token")
                    )
                else:
                    self.assertIsNone(
                        private(resource, "token")
                    )

                self.assertEqual(
                    private(resource, "retained"),
                    bool(retained),
                )

                before = snapshot()

                fork_child(
                    lambda: os._exit(94),
                    125,
                )

                self.assertEqual(snapshot(), before)

                observations.append(boundary)

            original = getattr(resource, method)

            def cleanup_callback(*args, **kwargs):

                if not after:
                    observe()

                result = original(*args, **kwargs)

                if after:
                    observe()

                return result

            def verification_failure(*args, **kwargs):

                raw_connections.append(
                    private(resource, "connection")
                )

                raise sentinel

            try:

                if acquisition_failure:

                    with patch.object(
                        resource,
                        method,
                        new=cleanup_callback,
                    ), patch.object(
                        owner,
                        "require_connection_operation",
                        new=verification_failure,
                    ):

                        with self.assertRaises(RuntimeError) as caught:
                            resource.open()

                    self.assertIs(
                        caught.exception,
                        sentinel,
                    )

                else:

                    resource.open()

                    raw_connections.append(
                        private(resource, "connection")
                    )

                    with patch.object(
                        resource,
                        method,
                        new=cleanup_callback,
                    ):
                        resource.close()

                self.assertEqual(observations, [boundary])

                self.assertEqual(resource.state, "CLOSED")
                self.assertEqual(owner.state, "HELD")

                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

                for name in (
                    "acquisition_resource",
                    "acquisition_phase",
                    "acquisition_permit",
                    "cleanup_resource",
                ):
                    self.assertIsNone(private(owner, name))

                self.assertFalse(
                    private(owner, "cleanup_in_progress")
                )

                self.assertFalse(
                    private(owner, "acquisition_step_busy")
                )

                self.assertFalse(
                    private(owner, "connection_tokens")
                )

                self.assertFalse(
                    private(owner, "retained_connections")
                )

                resource.close()

                verify_exclusion(database)

                replacement = ManagedConnection(
                    owner,
                    authority=authority,
                )

                replacement.open()

                try:

                    raw = private(replacement, "connection")
                    cursor = raw.execute("SELECT 42")

                    try:
                        self.assertEqual(
                            cursor.fetchone(), (42,)
                        )
                    finally:
                        cursor.close()

                finally:
                    replacement.close()

            finally:

                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")

            successor = DatabaseOwnership(database)

            try:
                successor.acquire()
                self.assertEqual(successor.state, "HELD")
            finally:
                successor.close()

        self.assertEqual(fd_snapshot(), baseline_fd)
        self.assertEqual(
            registry_snapshot(),
            baseline_registry,
        )

        print(
            "CLEANUP BOUNDARY:",
            "ACQUISITION_FAILURE" if acquisition_failure else "NORMAL",
            boundary,
            "PASS",
            flush=True,
        )

    def test_01_normal_before_close(self):
        self.run_boundary("BEFORE_CLOSE")

    def test_02_normal_before_retire(self):
        self.run_boundary("BEFORE_RETIRE")

    def test_03_normal_before_release(self):
        self.run_boundary("BEFORE_RELEASE")

    def test_04_normal_after_release(self):
        self.run_boundary("AFTER_RELEASE")

    def test_05_failure_before_close(self):
        self.run_boundary("BEFORE_CLOSE", True)

    def test_06_failure_before_retire(self):
        self.run_boundary("BEFORE_RETIRE", True)

    def test_07_failure_before_release(self):
        self.run_boundary("BEFORE_RELEASE", True)

    def test_08_failure_after_release(self):
        self.run_boundary("AFTER_RELEASE", True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
