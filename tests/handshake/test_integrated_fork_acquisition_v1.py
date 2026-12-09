"""Acquisition lifecycle regression.

Linux research scope only.
"""

import unittest

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection


class ForkAcquisitionTests(unittest.TestCase):

    def test_01_acquisition_context_available(self):
        self.assertTrue(
            callable(DatabaseOwnership._managed_acquisition)
        )

    def test_02_phase_transition_available(self):
        self.assertTrue(
            callable(DatabaseOwnership._advance_acquisition_phase)
        )

    def test_03_acquisition_step_available(self):
        self.assertTrue(
            callable(DatabaseOwnership._acquisition_step)
        )

    def test_04_managed_open_available(self):
        self.assertTrue(callable(ManagedConnection.open))

    def test_05_managed_close_available(self):
        self.assertTrue(callable(ManagedConnection.close))

    def test_06_retention_available(self):
        self.assertTrue(
            callable(DatabaseOwnership.retain_connection)
        )


class AcquisitionLifecycleTests(unittest.TestCase):

    def test_07_sqlite_lifecycle(self):
        import tempfile
        import sqlite3
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            authority = object()

            owner = DatabaseOwnership(
                root / "lifecycle.db",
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

            try:
                self.assertEqual(owner.state, "HELD")
                self.assertEqual(resource.state, "NEW")

                resource.open()

                self.assertEqual(resource.state, "OPEN")
                self.assertEqual(owner.active_count, 1)
                self.assertEqual(
                    owner.retained_connection_count, 1
                )

                resource.close()

                self.assertEqual(resource.state, "CLOSED")
                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

                resource.close()

                self.assertEqual(owner.state, "HELD")

            finally:
                owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")


class AcquisitionPhaseTests(unittest.TestCase):

    def test_08_acquisition_phase_order(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            authority = object()

            owner = DatabaseOwnership(
                root / "phase.db",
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

            transitions = []
            original = owner._advance_acquisition_phase

            def observe(resource, permit, expected, target):
                result = original(
                    resource, permit, expected, target
                )
                transitions.append((expected, target))
                return result

            try:
                with patch.object(
                    owner,
                    "_advance_acquisition_phase",
                    side_effect=observe,
                ):
                    resource.open()

                self.assertEqual(
                    transitions,
                    [
                        ("VALIDATING", "RETAINING"),
                        ("RETAINING", "ISSUING"),
                        ("ISSUING", "INITIALIZING"),
                        ("INITIALIZING", "VERIFYING"),
                        ("VERIFYING", "PUBLISHING"),
                    ],
                )

                self.assertEqual(resource.state, "OPEN")
                print("ACQUISITION PHASE ORDER: PASS")

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)


class AcquisitionGuardResetTests(unittest.TestCase):

    def test_09_guard_reset_after_success(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            authority = object()
            owner = DatabaseOwnership(
                root / "guard-reset.db",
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

            def verify_reset():
                for name in (
                    "acquisition_resource",
                    "acquisition_phase",
                    "acquisition_permit",
                ):
                    self.assertIsNone(
                        getattr(
                            owner,
                            "_DatabaseOwnership__" + name,
                        ),
                        name,
                    )

                self.assertFalse(
                    owner._DatabaseOwnership__acquisition_step_busy
                )

            try:
                verify_reset()

                resource.open()

                self.assertEqual(resource.state, "OPEN")
                verify_reset()

                resource.close()

                self.assertEqual(resource.state, "CLOSED")
                verify_reset()

                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)


class AcquisitionResourceTests(unittest.TestCase):

    def test_10_parent_resource_preservation(self):
        import os
        import sqlite3
        import tempfile
        from pathlib import Path

        def fd_snapshot():
            result = {}
            for entry in Path("/proc/self/fd").iterdir():
                try:
                    result[entry.name] = os.readlink(entry)
                except FileNotFoundError:
                    continue
            return result

        before = fd_snapshot()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            authority = object()

            owner = DatabaseOwnership(
                root / "resource.db",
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

            try:
                resource.open()

                raw = resource._ManagedConnection__connection

                self.assertIsNotNone(raw)
                self.assertEqual(owner.state, "HELD")
                self.assertEqual(resource.state, "OPEN")
                self.assertEqual(owner.active_count, 1)
                self.assertEqual(
                    owner.retained_connection_count, 1
                )

                cursor = raw.execute("SELECT 42")
                try:
                    self.assertEqual(cursor.fetchone(), (42,))
                finally:
                    cursor.close()

                resource.close()

                with self.assertRaises(sqlite3.ProgrammingError):
                    raw.execute("SELECT 42")

                self.assertEqual(resource.state, "CLOSED")
                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

                self.assertEqual(owner.state, "HELD")

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)

        self.assertEqual(fd_snapshot(), before)

        print("SQLITE USABILITY: PASS")
        print("RAW SQLITE CLOSED: PASS")
        print("PARENT FD SNAPSHOT: EXACT MATCH")


class AcquisitionRegistryTests(unittest.TestCase):

    def test_11_registry_preservation(self):
        import tempfile
        from pathlib import Path
        import integrated_fork_isolation_v1 as isolation

        mutex = isolation._registry_mutex
        weak_before = set(isolation._owners)
        strong_before = set(isolation._retained_owners)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            authority = object()

            owner = DatabaseOwnership(
                root / "registry.db",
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

            try:
                weak_held = set(isolation._owners)
                strong_held = set(isolation._retained_owners)

                self.assertIn(owner, weak_held)

                resource.open()

                self.assertEqual(resource.state, "OPEN")

                self.assertIs(
                    isolation._registry_mutex,
                    mutex,
                )

                resource.close()

                self.assertEqual(
                    set(isolation._owners),
                    weak_held,
                )

                self.assertEqual(
                    set(isolation._retained_owners),
                    strong_held,
                )

                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)

        self.assertIs(isolation._registry_mutex, mutex)

        self.assertEqual(
            set(isolation._owners),
            weak_before,
        )

        self.assertEqual(
            set(isolation._retained_owners),
            strong_before,
        )

        print("REGISTRY MUTEX: PRESERVED")
        print("WEAK REGISTRY: EXACT MATCH")
        print("STRONG REGISTRY: EXACT MATCH")


class AcquisitionExclusionTests(unittest.TestCase):

    def test_12_exclusive_ownership_preserved(self):
        import tempfile
        from pathlib import Path
        from test_integrated_managed_fork_v1 import (
            verify_exclusion,
        )

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            database = root / "exclusion.db"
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

            try:
                verify_exclusion(database)

                resource.open()

                self.assertEqual(resource.state, "OPEN")
                verify_exclusion(database)

                resource.close()

                self.assertEqual(resource.state, "CLOSED")
                self.assertEqual(owner.state, "HELD")
                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

                verify_exclusion(database)

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)

            successor = DatabaseOwnership(database)

            try:
                successor.acquire()
                self.assertEqual(successor.state, "HELD")
            finally:
                successor.close()

        print("INDEPENDENT PROCESS EXCLUSION: PASS")
        print("VERIFIED SUCCESSOR ACQUISITION: PASS")


class AcquisitionPermitTests(unittest.TestCase):

    def test_13_permit_identity_consistency(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            authority = object()

            owner = DatabaseOwnership(
                root / "permit.db",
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

            observed = []
            original = owner._advance_acquisition_phase

            def observe(current, permit, expected, target):
                self.assertIs(current, resource)
                self.assertIsNotNone(permit)

                self.assertIs(
                    owner._DatabaseOwnership__acquisition_resource,
                    resource,
                )

                self.assertIs(
                    owner._DatabaseOwnership__acquisition_permit,
                    permit,
                )

                observed.append(permit)

                return original(
                    current, permit, expected, target
                )

            try:
                with patch.object(
                    owner,
                    "_advance_acquisition_phase",
                    side_effect=observe,
                ):
                    resource.open()

                self.assertEqual(len(observed), 5)

                for permit in observed:
                    self.assertIs(permit, observed[0])

                self.assertIsNone(
                    owner._DatabaseOwnership__acquisition_permit
                )

                resource.close()

                self.assertEqual(owner.active_count, 0)
                self.assertEqual(
                    owner.retained_connection_count, 0
                )

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)

        print("PERMIT IDENTITY CONSISTENCY: PASS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
