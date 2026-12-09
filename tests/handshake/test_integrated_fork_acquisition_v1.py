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


class AcquisitionRuntimeForkTests(unittest.TestCase):

    def run_phase(self, phase):
        import os
        import sqlite3
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        import integrated_fork_isolation_v1 as isolation
        import integrated_managed_connection_v1 as managed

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

        baseline_fd = fd_snapshot()
        baseline_registry = registry_snapshot()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            root.chmod(0o700)

            database = root / "runtime-fork.db"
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

            expected = {
                "VALIDATING": (False, 0, 0),
                "RETAINING": (True, 0, 0),
                "ISSUING": (False, 0, 1),
                "INITIALIZING": (False, 1, 1),
                "VERIFYING": (False, 1, 1),
                "PUBLISHING": (False, 1, 1),
            }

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
                    private(resource, "connection"),
                    private(resource, "token"),
                    private(resource, "retained"),
                    fd_snapshot(),
                    registry_snapshot(),
                )

            def observe():
                self.assertEqual(
                    private(owner, "acquisition_phase"),
                    phase,
                )

                self.assertIs(
                    private(owner, "acquisition_resource"),
                    resource,
                )

                self.assertIsNotNone(
                    private(owner, "acquisition_permit")
                )

                self.assertEqual(owner.state, "HELD")
                self.assertEqual(resource.state, "OPENING")

                self.assertEqual(
                    (
                        private(owner, "acquisition_step_busy"),
                        owner.active_count,
                        owner.retained_connection_count,
                    ),
                    expected[phase],
                )

                before = snapshot()

                fork_child(
                    lambda: os._exit(94),
                    125,
                )

                self.assertEqual(snapshot(), before)
                observations.append(phase)

            def wrap(target, name, after=False):
                original = getattr(target, name)

                def callback(*args, **kwargs):
                    if not after:
                        if private(owner, "acquisition_phase") == phase:
                            observe()

                    result = original(*args, **kwargs)

                    if after:
                        if private(owner, "acquisition_phase") == phase:
                            observe()

                    return result

                return patch.object(
                    target,
                    name,
                    new=callback,
                )

            if phase == "VALIDATING":
                hook = wrap(
                    owner,
                    "_require_managed_resource",
                )

            elif phase == "RETAINING":
                hook = wrap(
                    resource,
                    "_require_retention_admission",
                )

            elif phase == "ISSUING":
                hook = wrap(
                    owner,
                    "begin_connection_operation",
                )

            elif phase == "INITIALIZING":
                hook = wrap(
                    managed.sqlite3,
                    "connect",
                )

            else:
                hook = wrap(
                    owner,
                    "require_connection_operation",
                    after=True,
                )

            try:
                with hook:
                    resource.open()

                self.assertEqual(observations, [phase])
                self.assertEqual(resource.state, "OPEN")
                self.assertEqual(owner.state, "HELD")

                for name in (
                    "acquisition_resource",
                    "acquisition_phase",
                    "acquisition_permit",
                ):
                    self.assertIsNone(private(owner, name))

                self.assertFalse(
                    private(owner, "acquisition_step_busy")
                )

                raw = private(resource, "connection")

                cursor = raw.execute("SELECT 42")
                try:
                    self.assertEqual(cursor.fetchone(), (42,))
                finally:
                    cursor.close()

                resource.close()
                resource.close()

                with self.assertRaises(sqlite3.ProgrammingError):
                    raw.execute("SELECT 42")

                self.assertEqual(resource.state, "CLOSED")
                self.assertEqual(owner.active_count, 0)
                self.assertEqual(owner.retained_connection_count, 0)

                verify_exclusion(database)

            finally:
                if resource.state == "OPEN":
                    resource.close()

                owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")

        self.assertEqual(fd_snapshot(), baseline_fd)
        self.assertEqual(registry_snapshot(), baseline_registry)

        print(
            "RUNTIME FORK PHASE:", phase,
            "PASS",
            flush=True,
        )

    def test_14_runtime_fork_validating(self):
        self.run_phase("VALIDATING")

    def test_15_runtime_fork_retaining(self):
        self.run_phase("RETAINING")

    def test_16_runtime_fork_issuing(self):
        self.run_phase("ISSUING")

    def test_17_runtime_fork_initializing(self):
        self.run_phase("INITIALIZING")

    def test_18_runtime_fork_verifying(self):
        self.run_phase("VERIFYING")

    def test_19_runtime_fork_publishing(self):
        self.run_phase("PUBLISHING")


if __name__ == "__main__":
    unittest.main(verbosity=2)
