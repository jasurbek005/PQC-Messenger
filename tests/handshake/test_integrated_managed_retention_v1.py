"""Managed resource retention regression tests.

Linux host research only.
Uncertain cleanup fixtures run in isolated subprocesses.
"""

import gc
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import weakref

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionCleanupFailed,
)

from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
)

from integrated_ownership_v1 import (
    OwnershipCleanupFailed,
    OwnershipInvalid,
)


class InjectedFailure(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def reject(expected, operation):
    try:
        operation()
    except expected:
        return
    raise AssertionError(
        f"Expected rejection: {expected.__name__}"
    )


class ConnectionProbe:

    def __init__(self, raw):
        self.raw = raw
        self.close_count = 0

    def execute(self, statement):
        raise sqlite3.OperationalError(
            "Injected PRAGMA failure"
        )

    def close(self):
        self.close_count += 1
        self.raw.close()


def verify_failed(owner, connection, authority, active):

    require(
        connection.state == "CLEANUP_FAILED",
        "Connection failure not latched",
    )

    require(
        owner.state == "CLEANUP_FAILED",
        "Owner failure not latched",
    )

    require(
        owner.active_count == active,
        "Unexpected token count",
    )

    require(
        owner.retained_connection_count == 1,
        "Resource retention lost",
    )

    reject(
        OwnershipCleanupFailed,
        lambda: owner.close(authority=authority),
    )

    reject(
        OwnershipInvalid,
        lambda: owner.require_held(
            authority=authority
        ),
    )

    for kind in OperationKind:
        reject(
            OwnershipInvalid,
            lambda: owner.begin_operation(
                kind,
                authority=authority,
            ),
        )

    reject(
        ManagedConnectionCleanupFailed,
        connection.close,
    )

    require(
        owner.retained_connection_count == 1,
        "Failed cleanup removed retention",
    )


def verify_clean(owner, connection, authority):

    require(
        connection.state == "CLOSED",
        "Connection not closed",
    )

    require(
        owner.active_count == 0,
        "Operation token leaked",
    )

    require(
        owner.retained_connection_count == 0,
        "Retention leaked",
    )

    owner.close(authority=authority)

    require(
        owner.state == "CLOSED",
        "Owner not closed",
    )


def run_scenario(scenario):

    with tempfile.TemporaryDirectory() as directory:

        os.chmod(directory, 0o700)

        authority = object()

        owner = DatabaseOwnership(
            Path(directory) / "managed.db",
            authority=authority,
        )

        owner.acquire(
            create=True,
            authority=authority,
        )

        connection = ManagedConnection(
            owner,
            authority=authority,
        )

        events = []

        def fault(method, after):

            original = getattr(owner, method)

            def injected(*args, **kwargs):

                events.append("before")

                if after:
                    original(*args, **kwargs)
                    events.append("after")

                raise InjectedFailure(scenario)

            return injected

        if scenario in (
            "retention_before",
            "retention_after",
            "token_before",
            "token_after",
        ):

            method = (
                "retain_connection"
                if scenario.startswith("retention")
                else "begin_connection_operation"
            )

            after = scenario.endswith("_after")

            with patch.object(
                owner,
                method,
                side_effect=fault(method, after),
            ):
                reject(
                    InjectedFailure,
                    connection.open,
                )

            require(
                events == (
                    ["before", "after"]
                    if after else ["before"]
                ),
                "Fault boundary not reached",
            )

            verify_failed(
                owner,
                connection,
                authority,
                int(scenario == "token_after"),
            )

        elif scenario == "sqlite_connect_failure":

            def fail_connect(*args, **kwargs):

                require(
                    owner.retained_connection_count == 1,
                    "SQLite acquisition without retention",
                )

                require(
                    owner.active_count == 1,
                    "SQLite acquisition without token",
                )

                raise sqlite3.OperationalError(
                    "Injected connect failure"
                )

            with patch(
                "integrated_managed_connection_v1.sqlite3.connect",
                side_effect=fail_connect,
            ) as mocked:

                reject(
                    sqlite3.OperationalError,
                    connection.open,
                )

                require(
                    mocked.call_count == 1,
                    "Unexpected connect count",
                )

            verify_failed(
                owner,
                connection,
                authority,
                1,
            )

        elif scenario in (
            "pragma_failure",
            "cleanup_entry_failure",
        ):

            original = sqlite3.connect
            probes = []

            def connect(*args, **kwargs):

                probe = ConnectionProbe(
                    original(*args, **kwargs)
                )

                probes.append(probe)
                return probe

            with patch(
                "integrated_managed_connection_v1.sqlite3.connect",
                side_effect=connect,
            ):

                if scenario == "pragma_failure":

                    reject(
                        sqlite3.OperationalError,
                        connection.open,
                    )

                else:

                    with patch.object(
                        owner,
                        "connection_cleanup",
                        side_effect=InjectedFailure(
                            "Cleanup entry failed"
                        ),
                    ):
                        reject(
                            InjectedFailure,
                            connection.open,
                        )

            require(
                len(probes) == 1,
                "SQLite probe not created",
            )

            if scenario == "pragma_failure":

                require(
                    probes[0].close_count == 1,
                    "SQLite closure not verified",
                )

                verify_clean(
                    owner,
                    connection,
                    authority,
                )

            else:

                require(
                    probes[0].close_count == 0,
                    "Unexpected resource cleanup",
                )

                verify_failed(
                    owner,
                    connection,
                    authority,
                    1,
                )

        elif scenario in (
            "release_before",
            "release_after",
        ):

            connection.open()

            method = "release_connection_retention"
            after = scenario.endswith("_after")

            with patch.object(
                owner,
                method,
                side_effect=fault(method, after),
            ):
                reject(
                    InjectedFailure,
                    connection.close,
                )

            require(
                events == (
                    ["before", "after"]
                    if after else ["before"]
                ),
                "Release fault boundary not reached",
            )

            verify_failed(
                owner,
                connection,
                authority,
                0,
            )

        elif scenario == "normal":

            connection.open()

            require(
                connection.state == "OPEN",
                "Connection not open",
            )

            require(
                owner.active_count == 1,
                "Missing connection token",
            )

            require(
                owner.retained_connection_count == 1,
                "Missing resource retention",
            )

            reject(
                LifecycleBusy,
                lambda: owner.close(
                    authority=authority
                ),
            )

            connection.require_open()
            connection.close()

            verify_clean(
                owner,
                connection,
                authority,
            )

        else:
            raise AssertionError(
                f"Unknown scenario: {scenario}"
            )

        failed = (
            connection.state == "CLEANUP_FAILED"
        )

        reference = weakref.ref(connection)

        del connection
        gc.collect()

        require(
            (reference() is not None) == failed,
            "Wrapper retention invariant violated",
        )

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )

        # Never retry uncertain resource cleanup.
        # Terminate deliberate failure fixtures.
        if failed:
            os._exit(0)


class ManagedRetentionTests(unittest.TestCase):

    def run_isolated(self, scenario):

        with tempfile.TemporaryDirectory() as scratch:

            environment = os.environ.copy()
            environment["TMPDIR"] = scratch

            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--scenario",
                    scenario,
                ],
                cwd=Path(__file__).resolve().parent,
                env=environment,
                capture_output=True,
                text=True,
                timeout=20,
            )

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            self.assertIn(
                f"SCENARIO PASS: {scenario}",
                result.stdout,
            )

    def test_01_retention_before_effect(self):
        self.run_isolated("retention_before")

    def test_02_retention_after_effect(self):
        self.run_isolated("retention_after")

    def test_03_token_before_effect(self):
        self.run_isolated("token_before")

    def test_04_token_after_effect(self):
        self.run_isolated("token_after")

    def test_05_sqlite_connect_failure(self):
        self.run_isolated("sqlite_connect_failure")

    def test_06_pragma_failure(self):
        self.run_isolated("pragma_failure")

    def test_07_cleanup_entry_failure(self):
        self.run_isolated("cleanup_entry_failure")

    def test_08_release_before_effect(self):
        self.run_isolated("release_before")

    def test_09_release_after_effect(self):
        self.run_isolated("release_after")

    def test_10_normal_retention_lifecycle(self):
        self.run_isolated("normal")



class RegistryResource:
    """Synthetic registry fixture, not a SQLite resource."""
    pass


class ManagedRegistryTests(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name).resolve()
        self.root.chmod(0o700)

        self.authority = object()
        self.foreign_authority = object()

        self.owner = DatabaseOwnership(
            self.root / "managed.db",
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

    def new_connection(self):
        return ManagedConnection(
            self.owner,
            authority=self.authority,
        )

    def open_connection(self):
        resource = self.new_connection()
        resource.open()
        self.addCleanup(resource.close)
        return resource

    def verify_counts(self, active, retained):
        self.assertEqual(self.owner.state, "HELD")
        self.assertEqual(self.owner.active_count, active)
        self.assertEqual(
            self.owner.retained_connection_count,
            retained,
        )

    def retain(self, resource):
        self.owner.retain_connection(
            resource,
            authority=self.authority,
        )

    def release(self, resource):
        self.owner.release_connection_retention(
            resource,
            authority=self.authority,
        )

    def close_owner(self):
        self.owner.close(authority=self.authority)

    def test_11_registry_strong_reference(self):
        resource = self.new_connection()
        resource.open()

        reference = weakref.ref(resource)
        del resource
        gc.collect()

        retained = reference()
        self.assertIsNotNone(retained)
        self.addCleanup(
            lambda: reference() is None or reference().close()
        )

        self.verify_counts(1, 1)
        retained.require_open()
        retained.close()

        self.verify_counts(0, 0)

        del retained
        gc.collect()

        self.assertIsNone(reference())

    def test_12_duplicate_registration(self):
        resource = self.new_connection()
        original = self.owner.retain_connection
        events = []

        def probe(candidate, *, authority, permit=None):
            original(candidate, authority=authority, permit=permit)
            self.verify_counts(0, 1)

            with self.assertRaises(LifecycleBusy):
                original(candidate, authority=authority)

            self.verify_counts(0, 1)
            events.append("duplicate_rejected")

        with patch.object(
            self.owner,
            "retain_connection",
            new=probe,
        ):
            resource.open()

        self.addCleanup(resource.close)
        self.assertEqual(events, ["duplicate_rejected"])
        self.verify_counts(1, 1)

        resource.close()
        self.verify_counts(0, 0)

    def test_13_registry_authority(self):
        resource = self.new_connection()
        original = self.owner.retain_connection
        events = []

        def probe(candidate, *, authority, permit=None):
            self.verify_counts(0, 0)

            with self.assertRaises(OwnershipInvalid):
                original(candidate)

            with self.assertRaises(OwnershipInvalid):
                original(
                    candidate,
                    authority=self.foreign_authority,
                )

            self.verify_counts(0, 0)
            original(candidate, authority=authority, permit=permit)
            self.verify_counts(0, 1)
            events.append("authority_verified")

        with patch.object(
            self.owner,
            "retain_connection",
            new=probe,
        ):
            resource.open()

        self.addCleanup(resource.close)
        self.assertEqual(events, ["authority_verified"])
        self.verify_counts(1, 1)

        resource.close()
        self.verify_counts(0, 0)

    def test_14_zero_token_release_blocked(self):
        resource = self.new_connection()
        original = self.owner.begin_connection_operation
        events = []

        def probe(candidate, *, authority, permit=None):
            self.assertIs(candidate, resource)
            self.verify_counts(0, 1)

            with self.assertRaises(LifecycleBusy):
                self.close_owner()

            self.verify_counts(0, 1)
            events.append("zero_token_release_rejected")

            return original(candidate, authority=authority, permit=permit)

        with patch.object(
            self.owner,
            "begin_connection_operation",
            new=probe,
        ):
            resource.open()

        self.addCleanup(resource.close)
        self.assertEqual(
            events,
            ["zero_token_release_rejected"],
        )

        self.verify_counts(1, 1)
        resource.close()
        self.verify_counts(0, 0)

    def test_15_release_outside_cleanup(self):
        resource = self.open_connection()

        with self.assertRaises(OwnershipInvalid):
            self.release(resource)

        self.verify_counts(1, 1)
        resource.require_open()

        resource.close()
        self.verify_counts(0, 0)

    def test_16_foreign_identity_and_authority(self):
        resource = self.open_connection()
        foreign = self.open_connection()

        original = self.owner.release_connection_retention
        events = []

        def probe(candidate, *, authority):
            self.assertIs(candidate, resource)
            self.verify_counts(1, 2)

            with self.assertRaisesRegex(
                OwnershipInvalid,
                "Cleanup resource binding mismatch",
            ):
                original(foreign, authority=authority)

            with self.assertRaises(OwnershipInvalid):
                original(candidate)

            with self.assertRaises(OwnershipInvalid):
                original(
                    candidate,
                    authority=self.foreign_authority,
                )

            self.verify_counts(1, 2)

            original(candidate, authority=authority)
            self.verify_counts(1, 1)
            events.append("identity_authority_verified")

        with patch.object(
            self.owner,
            "release_connection_retention",
            new=probe,
        ):
            resource.close()

        self.assertEqual(
            events,
            ["identity_authority_verified"],
        )

        foreign.require_open()
        self.verify_counts(1, 1)

        foreign.close()
        self.verify_counts(0, 0)

    def test_17_reentrant_release_blocked(self):
        resource = self.open_connection()
        original = self.owner.release_connection_retention
        events = []

        def probe(candidate, *, authority):
            self.verify_counts(0, 1)

            with self.assertRaises(LifecycleBusy):
                self.close_owner()

            original(candidate, authority=authority)
            self.verify_counts(0, 0)

            with self.assertRaises(LifecycleBusy):
                self.close_owner()

            self.verify_counts(0, 0)
            events.append("cleanup_boundary_verified")

        with patch.object(
            self.owner,
            "release_connection_retention",
            new=probe,
        ):
            resource.close()

        self.assertEqual(
            events,
            ["cleanup_boundary_verified"],
        )

        self.verify_counts(0, 0)
        self.close_owner()
        self.assertEqual(self.owner.state, "CLOSED")

    def test_18_standalone_retention_rejected(self):
        standalone = DatabaseOwnership(
            self.root / "standalone.db"
        )

        standalone.acquire(create=True)
        self.addCleanup(standalone.close)

        resource = ManagedConnection(
            standalone,
            authority=object(),
        )

        with self.assertRaises(OwnershipInvalid):
            standalone.retain_connection(resource)

        self.assertEqual(standalone.active_count, 0)
        self.assertEqual(
            standalone.retained_connection_count,
            0,
        )
        self.assertEqual(standalone.state, "HELD")

        standalone.close()
        self.assertEqual(standalone.state, "CLOSED")



def run_failure_latch_scenario(scenario):

    from integrated_database_ownership_v1 import (
        NestedConnectionCleanupBusy,
    )

    with tempfile.TemporaryDirectory() as directory:

        root = Path(directory).resolve()
        root.chmod(0o700)

        authority = object()
        foreign_authority = object()

        standalone = scenario == "fl_standalone"

        effective_authority = (
            None if standalone else authority
        )

        owner = DatabaseOwnership(
            root / "managed.db",
            authority=effective_authority,
        )

        owner.acquire(
            create=True,
            authority=effective_authority,
        )

        def verify_held():
            require(
                owner.state == "HELD",
                "Unexpected owner state",
            )
            require(
                owner.active_count == 0,
                "Unexpected active tokens",
            )
            require(
                owner.retained_connection_count == 0,
                "Unexpected retention",
            )

        def verify_failed(active, retained):
            require(
                owner.state == "CLEANUP_FAILED",
                "Failure latch lost",
            )
            require(
                owner.active_count == active,
                "Unexpected token count",
            )
            require(
                owner.retained_connection_count == retained,
                "Unexpected retention count",
            )

        def reject_admission():

            before = (
                owner.active_count,
                owner.retained_connection_count,
            )

            reject(
                OwnershipInvalid,
                lambda: owner.require_held(
                    authority=authority,
                ),
            )

            for kind in OperationKind:

                reject(
                    OwnershipInvalid,
                    lambda kind=kind: owner.begin_operation(
                        kind,
                        authority=authority,
                    ),
                )

            fresh = ManagedConnection(
                owner,
                authority=authority,
            )

            reject(
                OwnershipInvalid,
                lambda: owner.retain_connection(
                    fresh,
                    authority=authority,
                ),
            )

            reject(
                OwnershipInvalid,
                fresh.open,
            )

            require(
                fresh.state == "CLOSED",
                "Rejected wrapper did not close",
            )

            verify_failed(*before)

        def reject_release():

            before = (
                owner.active_count,
                owner.retained_connection_count,
            )

            reject(
                OwnershipCleanupFailed,
                lambda: owner.close(
                    authority=authority,
                ),
            )

            verify_failed(*before)

        if scenario == "fl_missing_authority":

            reject(
                OwnershipInvalid,
                owner.mark_managed_resource_failure,
            )

            verify_held()

        elif scenario == "fl_wrong_authority":

            reject(
                OwnershipInvalid,
                lambda: owner.mark_managed_resource_failure(
                    authority=foreign_authority,
                ),
            )

            verify_held()

        elif scenario == "fl_standalone":

            reject(
                OwnershipInvalid,
                owner.mark_managed_resource_failure,
            )

            verify_held()

        elif scenario == "fl_nested_cleanup":

            with owner.connection_cleanup(
                authority=authority,
            ):

                try:

                    with owner.connection_cleanup(
                        authority=authority,
                    ):
                        raise AssertionError(
                            "Nested cleanup entered"
                        )

                except NestedConnectionCleanupBusy as exc:

                    require(
                        type(exc) is NestedConnectionCleanupBusy,
                        "Incorrect rejection type",
                    )

                else:

                    raise AssertionError(
                        "Nested cleanup was accepted"
                    )

                verify_held()

            verify_held()

        elif scenario in (
            "fl_new_admission",
            "fl_existing_usage",
            "fl_release_blocked",
            "fl_healthy_drain",
            "fl_zero_release",
            "fl_sticky_failure",
        ):

            probes = []
            tokens = []

            class SQLiteProbe(sqlite3.Connection):

                def close(self):

                    self.close_count += 1

                    return super().close()

            real_connect = sqlite3.connect
            original_begin = owner.begin_connection_operation

            def connect(*args, **kwargs):

                kwargs["factory"] = SQLiteProbe

                raw = real_connect(*args, **kwargs)
                raw.close_count = 0

                probes.append(raw)

                return raw

            def begin(candidate, *, authority, permit=None):

                require(
                    candidate is resource,
                    "Connection resource identity mismatch",
                )

                token = original_begin(
                    candidate,
                    authority=authority,
                    permit=permit,
                )

                tokens.append(token)

                return token

            resource = ManagedConnection(
                owner,
                authority=authority,
            )

            with patch(
                "integrated_managed_connection_v1.sqlite3.connect",
                new=connect,
            ), patch.object(
                owner,
                "begin_connection_operation",
                new=begin,
            ):

                resource.open()

            require(
                len(probes) == 1,
                "Expected one SQLite resource",
            )

            require(
                len(tokens) == 1,
                "Expected one connection token",
            )

            raw = probes[0]
            token = tokens[0]

            require(
                resource.state == "OPEN",
                "Managed resource not open",
            )

            require(
                owner.state == "HELD",
                "Initial owner state mismatch",
            )

            require(
                owner.active_count == 1,
                "Initial token missing",
            )

            require(
                owner.retained_connection_count == 1,
                "Initial retention missing",
            )

            owner.require_connection_operation(
                resource,
                token,
                authority=authority,
            )

            resource.require_open()

            cursor = raw.execute("SELECT 42")

            try:
                require(
                    cursor.fetchone() == (42,),
                    "SQLite resource unavailable",
                )
            finally:
                cursor.close()

            # Inject an owner-level failure without
            # marking the healthy connection as failed.

            owner.mark_managed_resource_failure(
                authority=authority,
            )

            verify_failed(1, 1)

            require(
                resource.state == "OPEN",
                "Healthy resource state changed",
            )

            require(
                raw.close_count == 0,
                "Resource closed prematurely",
            )

            def drain():

                verify_failed(1, 1)

                resource.close()
                resource.close()

                require(
                    resource.state == "CLOSED",
                    "Healthy resource did not close",
                )

                require(
                    raw.close_count == 1,
                    "SQLite closure was not exactly once",
                )

                reject(
                    sqlite3.ProgrammingError,
                    lambda: raw.execute("SELECT 42"),
                )

                verify_failed(0, 0)

                print(
                    "HEALTHY SQLITE DRAIN: PASS",
                    flush=True,
                )

            if scenario == "fl_new_admission":

                reject_admission()
                verify_failed(1, 1)

            elif scenario == "fl_existing_usage":

                reject(
                    OwnershipInvalid,
                    lambda: owner.require_connection_operation(
                        resource,
                        token,
                        authority=authority,
                    ),
                )

                reject(
                    OwnershipInvalid,
                    resource.require_open,
                )

                reject(
                    OwnershipInvalid,
                    lambda: owner.require_held(
                        authority=authority,
                    ),
                )

                verify_failed(1, 1)

            elif scenario == "fl_release_blocked":

                reject_release()
                verify_failed(1, 1)

            elif scenario == "fl_healthy_drain":

                drain()
                reject_admission()

            elif scenario == "fl_zero_release":

                drain()
                reject_release()
                verify_failed(0, 0)

            elif scenario == "fl_sticky_failure":

                drain()

                for _ in range(3):

                    owner.mark_managed_resource_failure(
                        authority=authority,
                    )

                    verify_failed(0, 0)
                    reject_admission()
                    reject_release()

            reject_release()

            if scenario in (
                "fl_new_admission",
                "fl_existing_usage",
                "fl_release_blocked",
            ):

                verify_failed(1, 1)

                require(
                    resource.state == "OPEN",
                    "Unexpected wrapper state",
                )

                require(
                    raw.close_count == 0,
                    "Unexpected SQLite closure",
                )

            else:

                verify_failed(0, 0)

                require(
                    raw.close_count == 1,
                    "SQLite closure count changed",
                )

            print(
                "OWNER STATE:",
                owner.state,
                flush=True,
            )

            print(
                "ACTIVE TOKENS:",
                owner.active_count,
                flush=True,
            )

            print(
                "RETAINED RESOURCES:",
                owner.retained_connection_count,
                flush=True,
            )

            print(
                f"SCENARIO PASS: {scenario}",
                flush=True,
            )

            # Intentional uncertain ownership.
            # Never retry owner cleanup.

            os._exit(0)

        else:

            raise AssertionError(
                f"Unknown latch scenario: {scenario}"
            )

        owner.close(
            authority=effective_authority,
        )

        require(
            owner.state == "CLOSED",
            "Healthy owner did not close",
        )

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )


class ManagedFailureLatchTests(unittest.TestCase):

    def run_isolated(self, scenario):

        with tempfile.TemporaryDirectory() as scratch:

            environment = os.environ.copy()

            environment["TMPDIR"] = scratch
            environment["PYTHONOPTIMIZE"] = "0"

            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--latch-scenario",
                    scenario,
                ],
                cwd=Path(__file__).resolve().parent,
                env=environment,
                capture_output=True,
                text=True,
                timeout=20,
            )

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            self.assertIn(
                f"SCENARIO PASS: {scenario}",
                result.stdout,
            )

    def test_19_missing_failure_authority(self):
        self.run_isolated("fl_missing_authority")

    def test_20_wrong_failure_authority(self):
        self.run_isolated("fl_wrong_authority")

    def test_21_standalone_failure_rejected(self):
        self.run_isolated("fl_standalone")

    def test_22_nested_cleanup_rejection(self):
        self.run_isolated("fl_nested_cleanup")

    def test_23_new_admission_blocked(self):
        self.run_isolated("fl_new_admission")

    def test_24_existing_operation_blocked(self):
        self.run_isolated("fl_existing_usage")

    def test_25_ownership_release_blocked(self):
        self.run_isolated("fl_release_blocked")

    def test_26_healthy_resource_drain(self):
        self.run_isolated("fl_healthy_drain")

    def test_27_zero_token_zero_retention_release(self):
        self.run_isolated("fl_zero_release")

    def test_28_sticky_failure_state(self):
        self.run_isolated("fl_sticky_failure")



def run_retention_atomicity_scenario(scenario):

    import threading

    valid = (
        "cleanup_reentrant_release",
        "cleanup_reentrant_admission",
        "cleanup_concurrent_release",
        "cleanup_concurrent_admission",
        "acquire_concurrent_release",
        "acquire_concurrent_admission",
    )

    require(
        scenario in valid,
        "Unknown atomicity scenario",
    )

    acquisition = scenario.startswith("acquire_")
    concurrent = "_concurrent_" in scenario
    release = scenario.endswith("_release")

    with tempfile.TemporaryDirectory() as directory:

        root = Path(directory).resolve()
        root.chmod(0o700)

        authority = object()

        owner = DatabaseOwnership(
            root / "managed.db",
            authority=authority,
        )

        owner.acquire(
            create=True,
            authority=authority,
        )

        connection = ManagedConnection(
            owner,
            authority=authority,
        )

        if not acquisition:
            connection.open()

        method = (
            "begin_connection_operation"
            if acquisition
            else "release_connection_retention"
        )

        original = getattr(owner, method)

        attempted = threading.Event()
        completed = threading.Event()

        results = []
        events = []
        workers = []

        def contender_operation():

            if release:

                owner.close(
                    authority=authority,
                )

            else:

                owner.begin_operation(
                    OperationKind.WORKER,
                    authority=authority,
                )

        def contender():

            attempted.set()

            try:
                contender_operation()

            except BaseException as exc:
                results.append(type(exc))

            else:
                results.append("UNEXPECTED_ACCEPTANCE")

            finally:
                completed.set()

        def injected(*args, **kwargs):

            original(*args, **kwargs)

            events.append("after_effect")

            require(
                owner.state == "HELD",
                "Unexpected pre-failure owner state",
            )

            require(
                owner.active_count == int(acquisition),
                "Incorrect fault-window token count",
            )

            require(
                owner.retained_connection_count
                == int(acquisition),
                "Incorrect fault-window retention count",
            )

            print(
                "FAULT WINDOW:",
                owner.state,
                owner.active_count,
                owner.retained_connection_count,
                flush=True,
            )

            if concurrent:

                worker = threading.Thread(
                    target=contender,
                    daemon=True,
                )

                workers.append(worker)
                worker.start()

                require(
                    attempted.wait(3),
                    "Contender did not start",
                )

                require(
                    not completed.wait(0.15),
                    "Contender completed inside fault window",
                )

                events.append("contender_waiting")

            else:

                reject(
                    LifecycleBusy,
                    contender_operation,
                )

                events.append("reentrant_rejected")

            events.append("fault_raised")

            raise InjectedFailure(scenario)

        operation = (
            connection.open
            if acquisition
            else connection.close
        )

        with patch.object(
            owner,
            method,
            side_effect=injected,
        ):

            reject(
                InjectedFailure,
                operation,
            )

        expected_events = [
            "after_effect",
            (
                "contender_waiting"
                if concurrent
                else "reentrant_rejected"
            ),
            "fault_raised",
        ]

        require(
            events == expected_events,
            "Atomicity fault sequence mismatch",
        )

        if concurrent:

            require(
                completed.wait(3),
                "Contender did not complete",
            )

            require(
                len(workers) == 1,
                "Unexpected worker count",
            )

            workers[0].join(timeout=3)

            require(
                not workers[0].is_alive(),
                "Contender thread leaked",
            )

            expected = (
                OwnershipCleanupFailed
                if release
                else OwnershipInvalid
            )

            require(
                results == [expected],
                f"Unexpected contender result: {results}",
            )

            print(
                "CONCURRENT REJECTION:",
                expected.__name__,
                flush=True,
            )

        else:

            require(
                not workers and not results,
                "Unexpected concurrent activity",
            )

        verify_failed(
            owner,
            connection,
            authority,
            int(acquisition),
        )

        fresh = ManagedConnection(
            owner,
            authority=authority,
        )

        reject(
            OwnershipInvalid,
            fresh.open,
        )

        require(
            owner.retained_connection_count == 1,
            "Failure retention changed",
        )

        require(
            owner.active_count == int(acquisition),
            "Failure token count changed",
        )

        print(
            "FINAL OWNER:",
            owner.state,
            flush=True,
        )

        print(
            "FINAL CONNECTION:",
            connection.state,
            flush=True,
        )

        print(
            "ACTIVE TOKENS:",
            owner.active_count,
            flush=True,
        )

        print(
            "RETAINED CONNECTIONS:",
            owner.retained_connection_count,
            flush=True,
        )

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )

        # Deliberately poisoned owner.
        # No retry or failure-state reset.
        os._exit(0)


class ManagedRetentionAtomicityTests(unittest.TestCase):

    def run_isolated(self, scenario):

        with tempfile.TemporaryDirectory() as scratch:

            environment = os.environ.copy()

            environment["TMPDIR"] = scratch
            environment["PYTHONOPTIMIZE"] = "0"

            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--atomicity-scenario",
                    scenario,
                ],
                cwd=Path(__file__).resolve().parent,
                env=environment,
                capture_output=True,
                text=True,
                timeout=20,
            )

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            self.assertIn(
                f"SCENARIO PASS: {scenario}",
                result.stdout,
            )

            self.assertIn(
                "FINAL OWNER: CLEANUP_FAILED",
                result.stdout,
            )

            self.assertIn(
                "FINAL CONNECTION: CLEANUP_FAILED",
                result.stdout,
            )

    def test_29_cleanup_reentrant_release(self):
        self.run_isolated(
            "cleanup_reentrant_release"
        )

    def test_30_cleanup_reentrant_admission(self):
        self.run_isolated(
            "cleanup_reentrant_admission"
        )

    def test_31_cleanup_concurrent_release(self):
        self.run_isolated(
            "cleanup_concurrent_release"
        )

    def test_32_cleanup_concurrent_admission(self):
        self.run_isolated(
            "cleanup_concurrent_admission"
        )

    def test_33_acquire_concurrent_release(self):
        self.run_isolated(
            "acquire_concurrent_release"
        )

    def test_34_acquire_concurrent_admission(self):
        self.run_isolated(
            "acquire_concurrent_admission"
        )


if __name__ == "__main__":

    if len(sys.argv) == 3 and sys.argv[1] == "--scenario":
        run_scenario(sys.argv[2])
    elif (
        len(sys.argv) == 3
        and sys.argv[1] == "--latch-scenario"
    ):
        run_failure_latch_scenario(sys.argv[2])
    elif (
        len(sys.argv) == 3
        and sys.argv[1] == "--atomicity-scenario"
    ):
        run_retention_atomicity_scenario(sys.argv[2])
    else:
        unittest.main(verbosity=2)
