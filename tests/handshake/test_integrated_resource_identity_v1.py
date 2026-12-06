"""Managed resource identity regression tests."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_managed_connection_v1 import (
    ManagedConnection,
)

from integrated_ownership_v1 import (
    OwnershipInvalid,
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_scenario(scenario):

    with tempfile.TemporaryDirectory() as directory:

        root = Path(directory).resolve()
        root.chmod(0o700)

        authority = object()
        foreign_authority = object()

        owner = DatabaseOwnership(
            root / "managed.db",
            authority=authority,
        )

        owner.acquire(
            create=True,
            authority=authority,
        )

        foreign_owner = DatabaseOwnership(
            root / "foreign.db",
            authority=foreign_authority,
        )

        foreign_owner.acquire(
            create=True,
            authority=foreign_authority,
        )

        first = ManagedConnection(
            owner,
            authority=authority,
        )

        second = ManagedConnection(
            owner,
            authority=authority,
        )

        fresh = ManagedConnection(
            owner,
            authority=authority,
        )

        foreign = ManagedConnection(
            foreign_owner,
            authority=foreign_authority,
        )

        wrong_authority = ManagedConnection(
            owner,
            authority=foreign_authority,
        )

        probes = []

        class SQLiteProbe(sqlite3.Connection):

            def close(self):
                self.close_count += 1
                return super().close()

        real_connect = sqlite3.connect

        def connect(*args, **kwargs):

            kwargs["factory"] = SQLiteProbe

            raw = real_connect(*args, **kwargs)
            raw.close_count = 0

            probes.append(raw)

            return raw

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            new=connect,
        ):
            first.open()
            second.open()

        require(len(probes) == 2, "SQLite count mismatch")

        def snapshot():

            return (
                owner.state,
                owner.active_count,
                owner.retained_connection_count,
                first.state,
                second.state,
                fresh.state,
                foreign.state,
                wrong_authority.state,
                foreign_owner.state,
                foreign_owner.active_count,
                foreign_owner.retained_connection_count,
                tuple(raw.close_count for raw in probes),
            )

        def reject(operation):

            before = snapshot()

            try:
                operation()

            except OwnershipInvalid as exc:
                print(
                    "REJECTED:",
                    type(exc).__name__,
                    str(exc),
                    flush=True,
                )

            else:
                raise AssertionError(
                    "Invalid operation accepted"
                )

            require(
                snapshot() == before,
                "Rejected operation changed state",
            )

        def retain(resource):

            owner.retain_connection(
                resource,
                authority=authority,
            )

        def release(resource):

            owner.release_connection_retention(
                resource,
                authority=authority,
            )

        def latch(resource):

            owner.mark_managed_resource_failure(
                resource,
                authority=authority,
            )

        def generic_guard():

            return owner.connection_cleanup(
                authority=authority,
            )

        def bound_guard(resource):

            return owner.connection_cleanup(
                resource=resource,
                authority=authority,
            )

        require(
            snapshot()[:5] == (
                "HELD", 2, 2, "OPEN", "OPEN"
            ),
            "Initial state mismatch",
        )

        if scenario == "arbitrary_object":

            reject(lambda: retain(object()))

        elif scenario == "foreign_owner":

            reject(lambda: retain(foreign))

        elif scenario == "wrong_authority":

            reject(lambda: retain(wrong_authority))

        elif scenario == "generic_live_release":

            with generic_guard():
                reject(lambda: release(first))

        elif scenario == "foreign_failure_latch":

            reject(lambda: latch(foreign))

        elif scenario == "generic_cross_release":

            with generic_guard():
                reject(lambda: release(second))

        elif scenario == "new_resource_retention":

            reject(lambda: retain(fresh))

        elif scenario == "new_resource_latch":

            reject(lambda: latch(fresh))

        elif scenario == "bound_cross_release":

            with bound_guard(first):
                reject(lambda: release(second))

        elif scenario == "bound_open_self_release":

            with bound_guard(first):
                reject(lambda: release(first))

        elif scenario == "guard_binding_reset":

            with bound_guard(first):
                reject(lambda: release(first))

            with generic_guard():
                reject(lambda: release(first))

            with bound_guard(second):
                reject(lambda: release(first))

        elif scenario == "normal_lifecycle":

            pass

        else:

            raise AssertionError(
                f"Unknown scenario: {scenario}"
            )

        require(
            snapshot()[:5] == (
                "HELD", 2, 2, "OPEN", "OPEN"
            ),
            "Post-probe state mismatch",
        )

        for resource, raw in zip(
            (first, second),
            probes,
        ):

            resource.require_open()

            cursor = raw.execute("SELECT 42")

            try:
                require(
                    cursor.fetchone() == (42,),
                    "SQLite resource unavailable",
                )
            finally:
                cursor.close()

        first.close()
        first.close()

        require(
            snapshot()[:5] == (
                "HELD", 1, 1, "CLOSED", "OPEN"
            ),
            "First cleanup state mismatch",
        )

        require(
            [raw.close_count for raw in probes] == [1, 0],
            "First cleanup affected another resource",
        )

        second.require_open()

        second.close()
        second.close()

        require(
            snapshot()[:5] == (
                "HELD", 0, 0, "CLOSED", "CLOSED"
            ),
            "Final cleanup state mismatch",
        )

        require(
            [raw.close_count for raw in probes] == [1, 1],
            "SQLite closure was not exactly once",
        )

        for raw in probes:

            try:
                raw.execute("SELECT 42")

            except sqlite3.ProgrammingError:
                pass

            else:
                raise AssertionError(
                    "Closed SQLite resource still usable"
                )

        require(
            foreign_owner.state == "HELD",
            "Foreign owner affected",
        )

        require(
            foreign_owner.active_count == 0,
            "Foreign token count changed",
        )

        require(
            foreign_owner.retained_connection_count == 0,
            "Foreign retention count changed",
        )

        owner.close(authority=authority)

        foreign_owner.close(
            authority=foreign_authority,
        )

        require(
            owner.state == "CLOSED",
            "Owner did not close",
        )

        require(
            foreign_owner.state == "CLOSED",
            "Foreign owner did not close",
        )

        print(
            "SQLITE CLOSE COUNTS: 1, 1",
            flush=True,
        )

        print(
            "FINAL OWNER STATE: CLOSED",
            flush=True,
        )

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )


class ManagedResourceIdentityTests(unittest.TestCase):

    def run_isolated(self, scenario):

        with tempfile.TemporaryDirectory() as scratch:

            environment = os.environ.copy()

            environment["TMPDIR"] = scratch
            environment["PYTHONOPTIMIZE"] = "0"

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
                timeout=25,
            )

            output = result.stdout + result.stderr

            self.assertEqual(
                result.returncode,
                0,
                output,
            )

            self.assertIn(
                f"SCENARIO PASS: {scenario}",
                output,
            )

            self.assertIn(
                "FINAL OWNER STATE: CLOSED",
                output,
            )

            self.assertIn(
                "SQLITE CLOSE COUNTS: 1, 1",
                output,
            )

    def test_01_arbitrary_object_rejected(self):
        self.run_isolated("arbitrary_object")

    def test_02_foreign_owner_rejected(self):
        self.run_isolated("foreign_owner")

    def test_03_wrong_authority_rejected(self):
        self.run_isolated("wrong_authority")

    def test_04_generic_live_release_rejected(self):
        self.run_isolated("generic_live_release")

    def test_05_foreign_failure_latch_rejected(self):
        self.run_isolated("foreign_failure_latch")

    def test_06_generic_cross_release_rejected(self):
        self.run_isolated("generic_cross_release")

    def test_07_new_resource_retention_rejected(self):
        self.run_isolated("new_resource_retention")

    def test_08_new_resource_latch_rejected(self):
        self.run_isolated("new_resource_latch")

    def test_09_bound_cross_release_rejected(self):
        self.run_isolated("bound_cross_release")

    def test_10_bound_open_self_release_rejected(self):
        self.run_isolated("bound_open_self_release")

    def test_11_guard_binding_reset(self):
        self.run_isolated("guard_binding_reset")

    def test_12_normal_lifecycle(self):
        self.run_isolated("normal_lifecycle")


if __name__ == "__main__":

    if len(sys.argv) == 3 and sys.argv[1] == "--scenario":

        run_scenario(sys.argv[2])

    else:

        unittest.main()
