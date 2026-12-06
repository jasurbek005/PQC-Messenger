"""Permanent resource-bound connection token isolation tests.

Linux research only. No production or recovery authorization.
"""

import sqlite3
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
)
from integrated_ownership_v1 import OwnershipInvalid


class ConnectionTokenBindingTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        root = Path(self.directory.name)
        root.chmod(0o700)

        self.authority = object()

        self.owner = DatabaseOwnership(
            root / "managed.db",
            authority=self.authority,
        )
        self.owner.acquire(
            create=True,
            authority=self.authority,
        )

        self.addCleanup(
            self.owner.close,
            authority=self.authority,
        )

        self.first = ManagedConnection(
            self.owner,
            authority=self.authority,
        )

        self.second = ManagedConnection(
            self.owner,
            authority=self.authority,
        )

        self.tokens = []
        self.probes = []
        self.close_callback = None

        fixture = self

        class SQLiteProbe(sqlite3.Connection):

            def close(raw):
                raw.close_count += 1

                if fixture.close_callback is not None:
                    fixture.close_callback(raw)

                return super().close()

        real_connect = sqlite3.connect
        original_begin = self.owner.begin_connection_operation

        def connect(*args, **kwargs):
            kwargs["factory"] = SQLiteProbe

            raw = real_connect(*args, **kwargs)
            raw.close_count = 0

            self.probes.append(raw)

            return raw

        def begin(resource, *, authority, permit=None):
            token = original_begin(
                resource,
                authority=authority,
                permit=permit,
            )

            self.tokens.append((resource, token))
            return token

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            new=connect,
        ), patch.object(
            self.owner,
            "begin_connection_operation",
            new=begin,
        ):
            self.first.open()
            self.addCleanup(self.first.close)

            self.second.open()
            self.addCleanup(self.second.close)

        self.assertEqual(len(self.tokens), 2)
        self.assertEqual(len(self.probes), 2)

        self.assertIs(self.tokens[0][0], self.first)
        self.assertIs(self.tokens[1][0], self.second)

        self.t1 = self.tokens[0][1]
        self.t2 = self.tokens[1][1]

        self.assertIsNot(self.t1, self.t2)

        self.assertEqual(
            self.snapshot(),
            ("HELD", 2, 2, "OPEN", "OPEN", (0, 0)),
        )

    def snapshot(self):
        return (
            self.owner.state,
            self.owner.active_count,
            self.owner.retained_connection_count,
            self.first.state,
            self.second.state,
            tuple(
                raw.close_count
                for raw in self.probes
            ),
        )

    def reject(self, operation, expected=OwnershipInvalid):
        before = self.snapshot()

        with self.assertRaises(expected):
            operation()

        self.assertEqual(self.snapshot(), before)

    def validate(self, resource, token):
        self.owner.require_connection_operation(
            resource,
            token,
            authority=self.authority,
        )

    def retire(self, resource, token):
        self.owner.finish_connection_operation(
            resource,
            token,
            authority=self.authority,
        )

    def verify_live(self, raw):
        cursor = raw.execute("SELECT 42")

        try:
            self.assertEqual(cursor.fetchone(), (42,))
        finally:
            cursor.close()

    def verify_closed(self, raw):
        with self.assertRaises(sqlite3.ProgrammingError):
            raw.execute("SELECT 42")

    def verify_healthy(self):
        self.validate(self.first, self.t1)
        self.validate(self.second, self.t2)

        self.first.require_open()
        self.second.require_open()

        for raw in self.probes:
            self.verify_live(raw)

    def test_01_exact_resource_token_binding(self):
        self.verify_healthy()

    def test_02_duplicate_token_acquisition(self):
        self.reject(
            lambda: self.owner.begin_connection_operation(
                self.first,
                authority=self.authority,
            )
        )
        self.verify_healthy()

    def test_03_generic_token_validation(self):
        for token in (self.t1, self.t2):
            self.reject(
                lambda: self.owner.require_operation(
                    token,
                    authority=self.authority,
                )
            )
        self.verify_healthy()

    def test_04_generic_token_retirement(self):
        for token in (self.t1, self.t2):
            self.reject(
                lambda: self.owner.finish_operation(
                    token,
                    authority=self.authority,
                )
            )
        self.verify_healthy()

    def test_05_cross_resource_validation(self):
        self.reject(
            lambda: self.validate(self.first, self.t2)
        )
        self.reject(
            lambda: self.validate(self.second, self.t1)
        )
        self.verify_healthy()

    def test_06_cross_resource_retirement(self):
        self.reject(
            lambda: self.retire(self.first, self.t2)
        )
        self.reject(
            lambda: self.retire(self.second, self.t1)
        )
        self.verify_healthy()

    def test_07_foreign_owner_rejection(self):
        root = Path(self.directory.name)
        foreign_authority = object()

        foreign_owner = DatabaseOwnership(
            root / "foreign.db",
            authority=foreign_authority,
        )

        foreign_owner.acquire(
            create=True,
            authority=foreign_authority,
        )

        self.addCleanup(
            foreign_owner.close,
            authority=foreign_authority,
        )

        foreign = ManagedConnection(
            foreign_owner,
            authority=foreign_authority,
        )

        foreign.open()
        self.addCleanup(foreign.close)

        self.reject(
            lambda: self.validate(foreign, self.t1)
        )

        self.reject(
            lambda: self.retire(foreign, self.t1)
        )

        self.reject(
            lambda: foreign_owner.require_connection_operation(
                self.first,
                self.t1,
                authority=foreign_authority,
            )
        )

        self.assertEqual(foreign_owner.state, "HELD")
        self.assertEqual(foreign_owner.active_count, 1)
        self.assertEqual(
            foreign_owner.retained_connection_count,
            1,
        )

        foreign.require_open()
        self.verify_healthy()

    def test_08_wrong_authority(self):
        wrong = object()

        self.reject(
            lambda: self.owner.require_connection_operation(
                self.first,
                self.t1,
                authority=wrong,
            )
        )

        self.reject(
            lambda: self.owner.finish_connection_operation(
                self.first,
                self.t1,
                authority=wrong,
            )
        )

        self.reject(
            lambda: self.owner.begin_connection_operation(
                self.first,
                authority=wrong,
            )
        )

        self.verify_healthy()

    def test_09_retirement_outside_cleanup(self):
        self.reject(
            lambda: self.retire(self.first, self.t1)
        )

        self.reject(
            lambda: self.owner.close(
                authority=self.authority,
            ),
            expected=LifecycleBusy,
        )

        self.verify_healthy()

    def test_10_generic_cleanup_boundary(self):
        with self.owner.connection_cleanup(
            authority=self.authority,
        ):
            self.reject(
                lambda: self.retire(self.first, self.t1)
            )

        self.verify_healthy()

    def test_11_sqlite_close_callback_isolation(self):
        events = []

        def callback(raw):
            self.assertIs(raw, self.probes[0])

            events.append("close")

            self.assertEqual(
                self.snapshot(),
                ("HELD", 2, 2,
                 "CLOSING", "OPEN", (1, 0)),
            )

            self.verify_live(raw)

            self.reject(
                lambda: self.retire(
                    self.first,
                    self.t1,
                )
            )

            self.reject(
                lambda: self.retire(
                    self.second,
                    self.t2,
                )
            )

            self.reject(
                lambda: self.retire(
                    self.first,
                    self.t2,
                )
            )

            self.reject(
                lambda: self.owner.finish_operation(
                    self.t2,
                    authority=self.authority,
                )
            )

            self.verify_live(self.probes[1])

        self.close_callback = callback

        try:
            self.first.close()
        finally:
            self.close_callback = None

        self.assertEqual(events, ["close"])

        self.assertEqual(
            self.snapshot(),
            ("HELD", 1, 1,
             "CLOSED", "OPEN", (1, 0)),
        )

        self.verify_closed(self.probes[0])

        self.validate(self.second, self.t2)
        self.second.require_open()
        self.verify_live(self.probes[1])

        self.first.close()

        self.assertEqual(
            self.probes[0].close_count,
            1,
        )

    def test_12_verified_cleanup_and_legacy_compatibility(self):
        for kind in OperationKind:
            token = self.owner.begin_operation(
                kind,
                authority=self.authority,
            )

            try:
                self.owner.require_operation(
                    token,
                    authority=self.authority,
                )

                self.reject(
                    lambda: self.retire(
                        self.first,
                        token,
                    )
                )
            finally:
                self.owner.finish_operation(
                    token,
                    authority=self.authority,
                )

        self.verify_healthy()

        original = self.owner.finish_connection_operation
        events = []

        def finish(resource, token, *, authority):
            self.assertIs(resource, self.first)
            self.assertIs(token, self.t1)

            self.verify_closed(self.probes[0])

            self.assertEqual(
                self.snapshot(),
                ("HELD", 2, 2,
                 "CLOSING", "OPEN", (1, 0)),
            )

            original(
                resource,
                token,
                authority=authority,
            )

            self.assertEqual(self.owner.active_count, 1)
            self.assertEqual(
                self.owner.retained_connection_count,
                2,
            )

            events.append("retired")

        with patch.object(
            self.owner,
            "finish_connection_operation",
            new=finish,
        ):
            self.first.close()

        self.assertEqual(events, ["retired"])

        self.assertEqual(
            self.snapshot(),
            ("HELD", 1, 1,
             "CLOSED", "OPEN", (1, 0)),
        )

        self.second.require_open()
        self.verify_live(self.probes[1])

        self.first.close()
        self.second.close()
        self.second.close()

        self.verify_closed(self.probes[0])
        self.verify_closed(self.probes[1])

        self.assertEqual(
            self.snapshot(),
            ("HELD", 0, 0,
             "CLOSED", "CLOSED", (1, 1)),
        )

        self.owner.close(authority=self.authority)
        self.assertEqual(self.owner.state, "CLOSED")


if __name__ == "__main__":
    unittest.main()
