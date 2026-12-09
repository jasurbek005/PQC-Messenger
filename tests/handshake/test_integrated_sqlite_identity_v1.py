"""SQLite identity and configuration regression tests.

Linux host research scope.
Temporary databases and trusted test instrumentation.
No exact SQLite internal descriptor certification.
"""

import os
import sqlite3
import tempfile
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionError,
)

from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
)


def fd_snapshot():
    result = {}

    for name in os.listdir("/proc/self/fd"):
        try:
            result[name] = os.readlink(
                f"/proc/self/fd/{name}"
            )
        except FileNotFoundError:
            continue

    return result


def scalar(db, statement):
    with closing(db.execute(statement)) as cursor:
        row = cursor.fetchone()

        if row is None or len(row) != 1:
            raise AssertionError(
                "Unexpected scalar result"
            )

        return row[0]


class CursorProbe:

    def __init__(
        self,
        raw,
        *,
        fault=None,
        sentinel=None,
    ):
        self.raw = raw
        self.fault = fault
        self.sentinel = sentinel
        self.fetch_count = 0
        self.close_count = 0

    def fetchone(self):
        self.fetch_count += 1

        if self.fault == "mismatch":
            return (0,)

        if self.fault == "fetch":
            raise self.sentinel

        return self.raw.fetchone()

    def close(self):
        self.close_count += 1
        self.raw.close()

        if self.fault == "close":
            raise self.sentinel


class ConnectionProbe:

    def __init__(
        self,
        raw,
        *,
        target=None,
        fault=None,
        sentinel=None,
    ):
        self.raw = raw
        self.target = target
        self.fault = fault
        self.sentinel = sentinel
        self.statements = []
        self.cursors = {}
        self.close_count = 0

    def execute(self, statement, *args, **kwargs):
        self.statements.append(statement)

        cursor = self.raw.execute(
            statement, *args, **kwargs
        )

        probe = CursorProbe(
            cursor,
            fault=(
                self.fault
                if statement == self.target
                else None
            ),
            sentinel=self.sentinel,
        )

        self.cursors.setdefault(
            statement, []
        ).append(probe)

        return probe

    def close(self):
        self.close_count += 1
        self.raw.close()


class SQLiteIdentityTests(unittest.TestCase):

    def setUp(self):
        self.before = fd_snapshot()

        self.addCleanup(
            self.assert_descriptor_preservation
        )

        temp = tempfile.TemporaryDirectory(
            prefix="pqc-g06-test-"
        )

        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name).resolve()
        self.root.chmod(0o700)

    def assert_descriptor_preservation(self):
        self.assertEqual(
            self.before,
            fd_snapshot(),
        )

    def make_resource(self, name="managed.db"):
        authority = object()

        owner = DatabaseOwnership(
            self.root / name,
            authority=authority,
        )

        self.addCleanup(
            owner.close,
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

        self.addCleanup(resource.close)

        return owner, resource, authority

    def open_with_probe(
        self,
        resource,
        *,
        target=None,
        fault=None,
        sentinel=None,
    ):
        original = sqlite3.connect
        probes = []
        calls = []

        def connect(*args, **kwargs):
            calls.append((args, kwargs))

            probe = ConnectionProbe(
                original(*args, **kwargs),
                target=target,
                fault=fault,
                sentinel=sentinel,
            )

            probes.append(probe)

            return probe

        return (
            patch(
                "integrated_managed_connection_v1."
                "sqlite3.connect",
                side_effect=connect,
            ),
            probes,
            calls,
        )

    def assert_open(self, owner, resource):
        resource.require_open()

        self.assertEqual(resource.state, "OPEN")
        self.assertEqual(owner.state, "HELD")
        self.assertEqual(owner.active_count, 1)

        self.assertEqual(
            owner.retained_connection_count, 1
        )

    def assert_closed(self, owner, resource):
        self.assertEqual(resource.state, "CLOSED")
        self.assertEqual(owner.state, "HELD")
        self.assertEqual(owner.active_count, 0)

        self.assertEqual(
            owner.retained_connection_count, 0
        )

    def assert_open_policy(self, owner, calls):
        self.assertEqual(len(calls), 1)

        args, kwargs = calls[0]

        self.assertEqual(
            args,
            (
                owner.database_path.as_uri()
                + "?mode=rw",
            ),
        )

        self.assertIs(kwargs["uri"], True)
        self.assertIsNone(kwargs["isolation_level"])
        self.assertEqual(kwargs["timeout"], 5)

        self.assertIs(
            kwargs["check_same_thread"], True
        )

    def assert_readback(
        self, probe, statement, expected
    ):
        self.assertIn(statement, probe.cursors)

        cursors = probe.cursors[statement]

        self.assertEqual(len(cursors), 1)
        self.assertEqual(cursors[0].fetch_count, 1)
        self.assertEqual(cursors[0].close_count, 1)

        self.assertEqual(
            scalar(probe.raw, statement),
            expected,
        )

    def test_01_existing_database_uri(self):
        owner, resource, authority = (
            self.make_resource()
        )

        before = owner.database_path.stat()

        context, probes, calls = (
            self.open_with_probe(resource)
        )

        with context:
            resource.open()

        self.assert_open(owner, resource)
        self.assert_open_policy(owner, calls)

        self.assertEqual(len(probes), 1)

        self.assertEqual(
            scalar(probes[0].raw, "SELECT 42"),
            42,
        )

        after = owner.database_path.stat()

        self.assertEqual(
            (before.st_dev, before.st_ino),
            (after.st_dev, after.st_ino),
        )

        resource.close()
        self.assert_closed(owner, resource)

    def test_02_special_character_filenames(self):
        for name in (
            "space name.db",
            "unicode-ў.db",
            "reserved-?#%.db",
        ):
            with self.subTest(name=name):
                owner, resource, authority = (
                    self.make_resource(name)
                )

                context, probes, calls = (
                    self.open_with_probe(resource)
                )

                with context:
                    resource.open()

                self.assert_open(owner, resource)
                self.assert_open_policy(owner, calls)

                with closing(
                    probes[0].raw.execute(
                        "PRAGMA database_list"
                    )
                ) as cursor:
                    main = [
                        row
                        for row in cursor.fetchall()
                        if row[1] == "main"
                    ]

                self.assertEqual(len(main), 1)

                self.assertEqual(
                    Path(main[0][2]),
                    owner.database_path,
                )

                resource.close()
                self.assert_closed(owner, resource)

                owner.close(authority=authority)

    def test_03_existing_only_policy(self):
        owner, resource, authority = (
            self.make_resource()
        )

        context, probes, calls = (
            self.open_with_probe(resource)
        )

        with context:
            resource.open()

        self.assert_open_policy(owner, calls)

        missing = self.root / "missing.db"

        self.assertFalse(missing.exists())

        with self.assertRaises(
            sqlite3.OperationalError
        ):
            with closing(sqlite3.connect(
                missing.as_uri() + "?mode=rw",
                uri=True,
            )):
                pass

        self.assertFalse(missing.exists())

        resource.close()
        self.assert_closed(owner, resource)

    def test_04_foreign_keys_readback(self):
        owner, resource, authority = (
            self.make_resource()
        )

        context, probes, calls = (
            self.open_with_probe(resource)
        )

        with context:
            resource.open()

        self.assert_open(owner, resource)

        self.assert_readback(
            probes[0], "PRAGMA foreign_keys", 1
        )

        resource.close()
        self.assert_closed(owner, resource)

    def test_05_synchronous_readback(self):
        owner, resource, authority = (
            self.make_resource()
        )

        context, probes, calls = (
            self.open_with_probe(resource)
        )

        with context:
            resource.open()

        self.assert_open(owner, resource)

        self.assert_readback(
            probes[0], "PRAGMA synchronous", 2
        )

        resource.close()
        self.assert_closed(owner, resource)

    def run_initialization_failure(
        self, statement, fault
    ):
        owner, resource, authority = (
            self.make_resource()
        )

        sentinel = RuntimeError(
            "Injected initialization failure"
        )

        context, probes, calls = (
            self.open_with_probe(
                resource,
                target=statement,
                fault=fault,
                sentinel=sentinel,
            )
        )

        expected = (
            ManagedConnectionError
            if fault == "mismatch"
            else RuntimeError
        )

        with context:
            with self.assertRaises(expected) as error:
                resource.open()

        if fault == "mismatch":
            self.assertIn(
                "SQLite configuration verification failed",
                str(error.exception),
            )

            self.assertIn(
                statement,
                str(error.exception),
            )
        else:
            self.assertIs(
                error.exception,
                sentinel,
            )

        self.assertEqual(len(probes), 1)

        probe = probes[0]

        self.assertEqual(probe.close_count, 1)

        self.assertEqual(
            len(probe.cursors[statement]), 1
        )

        cursor = probe.cursors[statement][0]

        self.assertEqual(cursor.fetch_count, 1)
        self.assertEqual(cursor.close_count, 1)

        self.assert_closed(owner, resource)

        with self.assertRaises(
            ManagedConnectionError
        ):
            resource.require_open()

        with self.assertRaises(
            sqlite3.ProgrammingError
        ):
            probe.raw.execute("SELECT 42")

        resource.close()

        self.assertEqual(probe.close_count, 1)

        owner.require_held(authority=authority)

        replacement = ManagedConnection(
            owner,
            authority=authority,
        )

        self.addCleanup(replacement.close)

        replacement.open()

        self.assert_open(owner, replacement)

        replacement.close()

        self.assert_closed(owner, replacement)

    def test_06_foreign_keys_mismatch(self):
        self.run_initialization_failure(
            "PRAGMA foreign_keys",
            "mismatch",
        )

    def test_07_synchronous_mismatch(self):
        self.run_initialization_failure(
            "PRAGMA synchronous",
            "mismatch",
        )

    def test_08_readback_exception(self):
        self.run_initialization_failure(
            "PRAGMA foreign_keys",
            "fetch",
        )

    def test_09_cursor_closure_exception(self):
        self.run_initialization_failure(
            "PRAGMA synchronous",
            "close",
        )

    def run_journal_mode(self, mode):
        owner, resource, authority = (
            self.make_resource()
        )

        context, probes, calls = (
            self.open_with_probe(resource)
        )

        with context:
            resource.open()

        self.assert_open(owner, resource)

        db = probes[0].raw

        self.assertEqual(
            scalar(
                db,
                f"PRAGMA journal_mode={mode}",
            ).upper(),
            mode,
        )

        with closing(db.execute(
            "CREATE TABLE sample(value INTEGER)"
        )):
            pass

        with closing(db.execute(
            "INSERT INTO sample VALUES (42)"
        )):
            pass

        self.assertEqual(
            scalar(db, "SELECT value FROM sample"),
            42,
        )

        self.assertEqual(
            scalar(db, "PRAGMA foreign_keys"), 1
        )

        self.assertEqual(
            scalar(db, "PRAGMA synchronous"), 2
        )

        resource.close()
        self.assert_closed(owner, resource)

        replacement = ManagedConnection(
            owner,
            authority=authority,
        )

        self.addCleanup(replacement.close)

        context, probes, calls = (
            self.open_with_probe(replacement)
        )

        with context:
            replacement.open()

        self.assert_open(owner, replacement)

        self.assertEqual(
            scalar(
                probes[0].raw,
                "SELECT value FROM sample",
            ),
            42,
        )

        replacement.close()

        self.assert_closed(owner, replacement)

    def test_10_delete_journal(self):
        self.run_journal_mode("DELETE")

    def test_11_wal_journal(self):
        self.run_journal_mode("WAL")

    def test_12_lifecycle_descriptor_preservation(self):
        owner, resource, authority = (
            self.make_resource()
        )

        context, probes, calls = (
            self.open_with_probe(resource)
        )

        with context:
            resource.open()

        self.assert_open(owner, resource)

        with self.assertRaises(LifecycleBusy):
            owner.close(authority=authority)

        resource.close()
        resource.close()

        self.assertEqual(
            probes[0].close_count, 1
        )

        self.assert_closed(owner, resource)

        owner.close(authority=authority)

        self.assertEqual(owner.state, "CLOSED")

        self.assertEqual(
            self.before,
            fd_snapshot(),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
