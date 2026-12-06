"""Managed connection reentrant lifecycle tests.

Linux host research model only.
Fault injection at cooperating API boundaries.
"""

import sqlite3
import tempfile
import unittest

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


class ConnectionProbe:

    def __init__(self, raw):
        self.raw = raw
        self.on_execute = None
        self.on_close = None
        self.close_count = 0

    def execute(self, *args, **kwargs):
        if self.on_execute is not None:
            self.on_execute()

        return self.raw.execute(*args, **kwargs)

    def close(self):
        self.close_count += 1

        if self.on_close is not None:
            self.on_close()

        self.raw.close()


class ManagedConnectionTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        root = Path(temp.name).resolve()
        root.chmod(0o700)

        self.authority = object()

        self.owner = DatabaseOwnership(
            root / "managed.db",
            authority=self.authority,
        )

        self.addCleanup(
            self.owner.close,
            authority=self.authority,
        )

        self.owner.acquire(
            create=True,
            authority=self.authority,
        )

        self.connection = ManagedConnection(
            self.owner,
            authority=self.authority,
        )

        self.addCleanup(self.connection.close)

    def reject_reentrant_close(
        self,
        expected_state,
        expected_tokens,
    ):
        self.assertEqual(
            self.connection.state,
            expected_state,
        )

        self.assertEqual(
            self.owner.active_count,
            expected_tokens,
        )

        with self.assertRaisesRegex(
            ManagedConnectionError,
            "Reentrant connection lifecycle operation",
        ):
            self.connection.close()

        self.assertEqual(
            self.connection.state,
            expected_state,
        )

        self.assertEqual(
            self.owner.active_count,
            expected_tokens,
        )

    def assert_open(self):
        self.connection.require_open()

        self.assertEqual(
            self.connection.state, "OPEN"
        )

        self.assertEqual(
            self.owner.active_count, 1
        )

    def assert_closed(self):
        self.assertEqual(
            self.connection.state, "CLOSED"
        )

        self.assertEqual(
            self.owner.active_count, 0
        )

    def open_with_probe(self):
        real_connect = sqlite3.connect
        probes = []

        def connect(*args, **kwargs):
            probe = ConnectionProbe(
                real_connect(*args, **kwargs)
            )

            probes.append(probe)
            return probe

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            side_effect=connect,
        ):
            self.connection.open()

        self.assertEqual(len(probes), 1)
        self.assert_open()

        return probes[0]

    def test_01_reentry_during_validation(self):
        original = self.owner._require_held_internal
        observed = []

        def injected(*args, **kwargs):
            if not observed:
                observed.append(True)

                self.reject_reentrant_close(
                    "OPENING", 0
                )

            return original(*args, **kwargs)

        with patch.object(
            self.owner,
            "_require_held_internal",
            side_effect=injected,
        ):
            self.connection.open()

        self.assertTrue(observed)
        self.assert_open()

    def test_02_reentry_during_token_admission(self):
        original = self.owner.begin_connection_operation
        observed = []

        def injected(*args, **kwargs):
            token = original(*args, **kwargs)

            self.reject_reentrant_close(
                "OPENING", 1
            )

            observed.append(True)
            return token

        with patch.object(
            self.owner,
            "begin_connection_operation",
            side_effect=injected,
        ):
            self.connection.open()

        self.assertEqual(observed, [True])
        self.assert_open()

    def test_03_reentry_during_sqlite_creation(self):
        original = sqlite3.connect
        observed = []

        def injected(*args, **kwargs):
            self.reject_reentrant_close(
                "OPENING", 1
            )

            observed.append(True)
            return original(*args, **kwargs)

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            side_effect=injected,
        ):
            self.connection.open()

        self.assertEqual(observed, [True])
        self.assert_open()

    def test_04_reentry_during_pragma(self):
        original = sqlite3.connect
        observed = []

        def reentry():
            self.reject_reentrant_close(
                "OPENING", 1
            )
            observed.append(True)

        def injected(*args, **kwargs):
            probe = ConnectionProbe(
                original(*args, **kwargs)
            )

            probe.on_execute = reentry
            return probe

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            side_effect=injected,
        ):
            self.connection.open()

        self.assertGreaterEqual(len(observed), 2)
        self.assert_open()

    def test_05_reentry_during_resource_close(self):
        probe = self.open_with_probe()
        observed = []

        def reentry():
            self.reject_reentrant_close(
                "CLOSING", 1
            )

            observed.append(True)

        probe.on_close = reentry

        self.connection.close()

        self.assertEqual(observed, [True])
        self.assertEqual(probe.close_count, 1)
        self.assert_closed()

    def test_06_reentry_during_token_retirement(self):
        probe = self.open_with_probe()
        original = self.owner.finish_connection_operation
        observed = []

        def injected(*args, **kwargs):
            self.assertEqual(
                probe.close_count, 1
            )

            self.reject_reentrant_close(
                "CLOSING", 1
            )

            observed.append(True)

            return original(*args, **kwargs)

        with patch.object(
            self.owner,
            "finish_connection_operation",
            side_effect=injected,
        ):
            self.connection.close()

        self.assertEqual(observed, [True])
        self.assert_closed()

    def test_07_reentrant_open_rejection(self):
        original = sqlite3.connect
        observed = []

        def injected(*args, **kwargs):
            with self.assertRaises(
                ManagedConnectionError
            ):
                self.connection.open()

            observed.append("OPENING")

            return original(*args, **kwargs)

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            side_effect=injected,
        ):
            self.connection.open()

        self.assert_open()

        original_finish = self.owner.finish_connection_operation

        def finish(*args, **kwargs):
            with self.assertRaises(
                ManagedConnectionError
            ):
                self.connection.open()

            observed.append("CLOSING")

            return original_finish(
                *args, **kwargs
            )

        with patch.object(
            self.owner,
            "finish_connection_operation",
            side_effect=finish,
        ):
            self.connection.close()

        self.assertEqual(
            observed, ["OPENING", "CLOSING"]
        )

        self.assert_closed()

    def test_08_token_and_exclusion_preservation(self):
        original = sqlite3.connect
        observed = []

        def injected(*args, **kwargs):
            self.reject_reentrant_close(
                "OPENING", 1
            )

            with self.assertRaises(LifecycleBusy):
                self.owner.close(
                    authority=self.authority,
                )

            with self.assertRaises(LifecycleBusy):
                self.owner.require_held(
                    authority=self.authority,
                )

            self.assertEqual(self.owner.state, "HELD")
            self.assertEqual(
                self.owner.retained_connection_count, 1
            )

            self.assertEqual(
                self.owner.active_count, 1
            )

            observed.append(True)

            return original(*args, **kwargs)

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            side_effect=injected,
        ):
            self.connection.open()

        self.assertEqual(observed, [True])
        self.assert_open()

    def test_09_normal_lifecycle(self):
        self.assertEqual(
            self.connection.state, "NEW"
        )

        self.assertEqual(
            self.owner.active_count, 0
        )

        self.connection.open()
        self.assert_open()

        with self.assertRaises(LifecycleBusy):
            self.owner.close(
                authority=self.authority,
            )

        self.connection.close()
        self.assert_closed()

        self.owner.close(
            authority=self.authority,
        )

        self.assertEqual(
            self.owner.state, "CLOSED"
        )

    def test_10_double_close_idempotence(self):
        probe = self.open_with_probe()

        self.connection.close()
        self.connection.close()

        self.assertEqual(probe.close_count, 1)
        self.assert_closed()

        with self.assertRaises(
            ManagedConnectionError
        ):
            self.connection.open()

        self.assert_closed()


if __name__ == "__main__":
    unittest.main(verbosity=2)
