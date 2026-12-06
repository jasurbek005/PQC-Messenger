"""Managed resource cleanup callback isolation tests."""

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
    NestedConnectionCleanupBusy,
)

from integrated_managed_connection_v1 import (
    ManagedConnection,
)

from integrated_ownership_v1 import OwnershipInvalid

from test_integrated_managed_retention_v1 import (
    LifecycleBusy,
    OperationKind,
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_scenario(scenario):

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

        first = ManagedConnection(
            owner,
            authority=authority,
        )

        second = ManagedConnection(
            owner,
            authority=authority,
        )

        probes = []
        events = []
        rejections = []

        callback_enabled = False

        def snapshot():

            return (
                owner.state,
                owner.active_count,
                owner.retained_connection_count,
                first.state,
                second.state,
                tuple(raw.close_count for raw in probes),
            )

        def reject(expected, operation):

            before = snapshot()

            try:
                operation()

            except expected as exc:

                rejections.append(type(exc).__name__)

                print(
                    "CALLBACK REJECTED:",
                    type(exc).__name__,
                    flush=True,
                )

            else:
                raise AssertionError(
                    "Invalid callback operation accepted"
                )

            require(
                snapshot() == before,
                "Rejected callback changed state",
            )

        def release(resource):

            owner.release_connection_retention(
                resource,
                authority=authority,
            )

        def callback():

            require(
                owner.state == "HELD",
                "Unexpected callback owner state",
            )

            require(
                first.state == "CLOSING",
                "First connection not closing",
            )

            require(
                second.state == "OPEN",
                "Second connection affected",
            )

            if scenario == "close_cross_resource":

                reject(
                    OwnershipInvalid,
                    lambda: release(second),
                )

            elif scenario == "close_self_release":

                reject(
                    OwnershipInvalid,
                    lambda: release(first),
                )

            elif scenario == "nested_cleanup":

                reject(
                    NestedConnectionCleanupBusy,
                    second.close,
                )

            elif scenario == "new_admission":

                for kind in OperationKind:

                    reject(
                        LifecycleBusy,
                        lambda kind=kind: owner.begin_operation(
                            kind,
                            authority=authority,
                        ),
                    )

            elif scenario == "owner_release":

                reject(
                    LifecycleBusy,
                    lambda: owner.close(
                        authority=authority,
                    ),
                )

            else:

                raise AssertionError(
                    f"Unexpected SQLite callback: {scenario}"
                )

        class SQLiteProbe(sqlite3.Connection):

            def close(self):

                self.close_count += 1

                if callback_enabled:

                    require(
                        self is probes[0],
                        "Wrong callback resource",
                    )

                    require(
                        owner.active_count == 2,
                        "Token retired before SQLite closure",
                    )

                    require(
                        owner.retained_connection_count == 2,
                        "Retention released before closure",
                    )

                    events.append("sqlite_close_callback")

                    callback()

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

        require(
            len(probes) == 2,
            "Expected two SQLite resources",
        )

        require(
            snapshot() == (
                "HELD", 2, 2,
                "OPEN", "OPEN",
                (0, 0),
            ),
            "Initial lifecycle mismatch",
        )

        def verify_first_raw_closed():

            try:
                probes[0].execute("SELECT 42")

            except sqlite3.ProgrammingError:
                pass

            else:
                raise AssertionError(
                    "First SQLite resource still usable"
                )

        if scenario == "token_self_release":

            original = owner.finish_connection_operation

            def finish(resource, token, *, authority):

                require(
                    resource is first,
                    "Token retirement resource mismatch",
                )

                events.append("token_retirement_callback")

                require(
                    snapshot() == (
                        "HELD", 2, 2,
                        "CLOSING", "OPEN",
                        (1, 0),
                    ),
                    "Token callback boundary mismatch",
                )

                verify_first_raw_closed()

                reject(
                    OwnershipInvalid,
                    lambda: release(first),
                )

                return original(
                    resource,
                    token,
                    authority=authority,
                )

            with patch.object(
                owner,
                "finish_connection_operation",
                new=finish,
            ):

                first.close()

            expected_event = "token_retirement_callback"

        elif scenario == "retention_cross_resource":

            original = owner.release_connection_retention

            def release_probe(resource, *, authority):

                events.append("retention_release_callback")

                require(
                    resource is first,
                    "Unexpected retention resource",
                )

                require(
                    snapshot() == (
                        "HELD", 1, 2,
                        "CLOSING", "OPEN",
                        (1, 0),
                    ),
                    "Retention callback boundary mismatch",
                )

                verify_first_raw_closed()

                reject(
                    OwnershipInvalid,
                    lambda: original(
                        second,
                        authority=authority,
                    ),
                )

                return original(
                    resource,
                    authority=authority,
                )

            with patch.object(
                owner,
                "release_connection_retention",
                new=release_probe,
            ):

                first.close()

            expected_event = "retention_release_callback"

        elif scenario in (
            "close_cross_resource",
            "close_self_release",
            "nested_cleanup",
            "new_admission",
            "owner_release",
        ):

            callback_enabled = True

            try:
                first.close()
            finally:
                callback_enabled = False

            expected_event = "sqlite_close_callback"

        else:

            raise AssertionError(
                f"Unknown scenario: {scenario}"
            )

        require(
            events == [expected_event],
            "Callback not executed exactly once",
        )

        expected_rejections = (
            len(OperationKind)
            if scenario == "new_admission"
            else 1
        )

        require(
            len(rejections) == expected_rejections,
            "Unexpected rejection count",
        )

        require(
            snapshot() == (
                "HELD", 1, 1,
                "CLOSED", "OPEN",
                (1, 0),
            ),
            "First cleanup isolation failed",
        )

        verify_first_raw_closed()

        second.require_open()

        cursor = probes[1].execute("SELECT 42")

        try:

            require(
                cursor.fetchone() == (42,),
                "Second SQLite resource unavailable",
            )

        finally:
            cursor.close()

        first.close()

        require(
            snapshot() == (
                "HELD", 1, 1,
                "CLOSED", "OPEN",
                (1, 0),
            ),
            "Repeated first close changed state",
        )

        second.close()
        second.close()

        require(
            snapshot() == (
                "HELD", 0, 0,
                "CLOSED", "CLOSED",
                (1, 1),
            ),
            "Final cleanup mismatch",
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

        owner.close(authority=authority)

        require(
            owner.state == "CLOSED",
            "Owner did not close",
        )

        print(
            "CALLBACK COUNT: 1",
            flush=True,
        )

        print(
            "REJECTION COUNT:",
            len(rejections),
            flush=True,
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


class ManagedResourceCallbackTests(unittest.TestCase):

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

            expected_rejections = (
                len(OperationKind)
                if scenario == "new_admission"
                else 1
            )

            for marker in (
                f"SCENARIO PASS: {scenario}",
                "CALLBACK COUNT: 1",
                f"REJECTION COUNT: {expected_rejections}",
                "SQLITE CLOSE COUNTS: 1, 1",
                "FINAL OWNER STATE: CLOSED",
            ):

                self.assertIn(
                    marker,
                    result.stdout.splitlines(),
                    output,
                )

    def test_13_close_cross_resource_release(self):
        self.run_isolated("close_cross_resource")

    def test_14_close_self_release(self):
        self.run_isolated("close_self_release")

    def test_15_token_retirement_self_release(self):
        self.run_isolated("token_self_release")

    def test_16_retention_cross_resource_release(self):
        self.run_isolated("retention_cross_resource")

    def test_17_nested_cleanup_rejected(self):
        self.run_isolated("nested_cleanup")

    def test_18_new_admission_rejected(self):
        self.run_isolated("new_admission")

    def test_19_owner_release_rejected(self):
        self.run_isolated("owner_release")


if __name__ == "__main__":

    if len(sys.argv) == 3 and sys.argv[1] == "--scenario":

        run_scenario(sys.argv[2])

    else:

        unittest.main()
