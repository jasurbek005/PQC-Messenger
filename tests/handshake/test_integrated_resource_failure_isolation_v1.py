"""Managed resource cleanup failure isolation regression."""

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

from integrated_database_ownership_v1 import DatabaseOwnership

from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionCleanupFailed,
)

from integrated_ownership_v1 import OwnershipInvalid

from test_integrated_managed_retention_v1 import (
    OperationKind,
    OwnershipCleanupFailed,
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


SCENARIOS = (
    "sqlite_before",
    "sqlite_after",
    "token_before",
    "token_after",
    "retention_before",
    "retention_after",
)


def run_scenario(scenario):

    require(
        scenario in SCENARIOS,
        f"Unknown scenario: {scenario}",
    )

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
        tokens = []
        events = []

        class SQLiteProbe(sqlite3.Connection):

            def close(self):

                self.close_count += 1

                if self is probes[0]:

                    if scenario == "sqlite_before":

                        events.append("sqlite_before")

                        raise InjectedFailure(
                            "SQLite close before effect"
                        )

                result = super().close()

                self.native_closed = True

                if self is probes[0]:

                    if scenario == "sqlite_after":

                        events.append("sqlite_after")

                        raise InjectedFailure(
                            "SQLite close after effect"
                        )

                return result

        real_connect = sqlite3.connect
        original_begin = owner.begin_connection_operation

        def connect(*args, **kwargs):

            kwargs["factory"] = SQLiteProbe

            raw = real_connect(*args, **kwargs)

            raw.close_count = 0
            raw.native_closed = False

            probes.append(raw)

            return raw

        def begin(resource, *, authority, permit=None):

            require(
                len(tokens) < 2,
                "Unexpected token admission",
            )

            expected_resource = (
                first if not tokens else second
            )

            require(
                resource is expected_resource,
                "Wrong token acquisition resource",
            )

            token = original_begin(
                resource,
                authority=authority,
                permit=permit,
            )

            tokens.append(token)

            return token

        with patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            new=connect,
        ), patch.object(
            owner,
            "begin_connection_operation",
            new=begin,
        ):

            first.open()
            second.open()

        require(len(probes) == 2, "SQLite count mismatch")
        require(len(tokens) == 2, "Token count mismatch")

        def snapshot():

            return (
                owner.state,
                owner.active_count,
                owner.retained_connection_count,
                first.state,
                second.state,
                tuple(raw.close_count for raw in probes),
            )

        def reject_unchanged(expected, operation):

            before = snapshot()

            reject(expected, operation)

            require(
                snapshot() == before,
                "Rejected operation changed lifecycle",
            )

        def verify_raw_closed(raw):

            require(
                raw.native_closed,
                "Native closure not recorded",
            )

            reject(
                sqlite3.ProgrammingError,
                lambda: raw.execute("SELECT 42"),
            )

        require(
            snapshot() == (
                "HELD", 2, 2,
                "OPEN", "OPEN",
                (0, 0),
            ),
            "Initial lifecycle mismatch",
        )

        first.require_open()
        second.require_open()

        if scenario.startswith("sqlite_"):

            reject(
                ManagedConnectionCleanupFailed,
                first.close,
            )

        elif scenario.startswith("token_"):

            original = owner.finish_connection_operation

            def finish(resource, token, *, authority):

                require(
                    resource is first,
                    "Wrong token retirement resource",
                )

                require(
                    token is tokens[0],
                    "Wrong retirement token",
                )

                require(
                    snapshot() == (
                        "HELD", 2, 2,
                        "CLOSING", "OPEN",
                        (1, 0),
                    ),
                    "Token failure boundary mismatch",
                )

                verify_raw_closed(probes[0])

                if scenario == "token_after":

                    original(
                        resource,
                        token,
                        authority=authority,
                    )

                    require(
                        owner.active_count == 1,
                        "Token retirement effect missing",
                    )

                events.append(scenario)

                raise InjectedFailure(scenario)

            with patch.object(
                owner,
                "finish_connection_operation",
                new=finish,
            ):

                reject(
                    ManagedConnectionCleanupFailed,
                    first.close,
                )

        else:

            original = owner.release_connection_retention

            def release(resource, *, authority):

                require(
                    resource is first,
                    "Wrong retention resource",
                )

                require(
                    snapshot() == (
                        "HELD", 1, 2,
                        "CLOSING", "OPEN",
                        (1, 0),
                    ),
                    "Retention failure boundary mismatch",
                )

                verify_raw_closed(probes[0])

                if scenario == "retention_after":

                    original(
                        resource,
                        authority=authority,
                    )

                    require(
                        owner.retained_connection_count == 1,
                        "Retention removal effect missing",
                    )

                events.append(scenario)

                raise InjectedFailure(scenario)

            with patch.object(
                owner,
                "release_connection_retention",
                new=release,
            ):

                reject(
                    InjectedFailure,
                    first.close,
                )

        require(
            events == [scenario],
            "Fault injection count mismatch",
        )

        expected_active = (
            2 if scenario in (
                "sqlite_before",
                "sqlite_after",
                "token_before",
            )
            else 1
        )

        require(
            snapshot() == (
                "CLEANUP_FAILED",
                expected_active,
                2,
                "CLEANUP_FAILED",
                "OPEN",
                (1, 0),
            ),
            "Post-failure isolation mismatch",
        )

        if scenario == "sqlite_before":

            require(
                not probes[0].native_closed,
                "Unexpected native closure",
            )

            cursor = probes[0].execute("SELECT 42")

            try:
                require(
                    cursor.fetchone() == (42,),
                    "Before-effect SQLite state mismatch",
                )
            finally:
                cursor.close()

        else:

            verify_raw_closed(probes[0])

        def verify_admission_blocked():

            reject_unchanged(
                OwnershipInvalid,
                lambda: owner.require_held(
                    authority=authority,
                ),
            )

            for kind in OperationKind:

                reject_unchanged(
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

            reject_unchanged(
                OwnershipInvalid,
                fresh.open,
            )

            require(
                fresh.state == "CLOSED",
                "Rejected fresh resource not closed",
            )

        def verify_owner_release_blocked():

            reject_unchanged(
                OwnershipCleanupFailed,
                lambda: owner.close(
                    authority=authority,
                ),
            )

        def verify_failed_retry_blocked():

            reject_unchanged(
                ManagedConnectionCleanupFailed,
                first.close,
            )

        verify_admission_blocked()
        verify_owner_release_blocked()
        verify_failed_retry_blocked()

        reject_unchanged(
            OwnershipInvalid,
            second.require_open,
        )

        # Healthy cleanup must remain available,
        # even though ordinary usage is blocked.

        second.close()
        second.close()

        final_active = expected_active - 1

        require(
            snapshot() == (
                "CLEANUP_FAILED",
                final_active,
                1,
                "CLEANUP_FAILED",
                "CLOSED",
                (1, 1),
            ),
            "Healthy resource drain failed",
        )

        verify_raw_closed(probes[1])

        verify_admission_blocked()
        verify_owner_release_blocked()
        verify_failed_retry_blocked()

        # Repeated failure notifications must not
        # clear the latch or duplicate retention.

        for _ in range(3):

            before = snapshot()

            owner.mark_managed_resource_failure(
                first,
                authority=authority,
            )

            require(
                snapshot() == before,
                "Failure latch was not sticky",
            )

        # Generic cleanup cannot remove a failed
        # resource from the retention registry.

        with owner.connection_cleanup(
            authority=authority,
        ):

            reject_unchanged(
                OwnershipInvalid,
                lambda: owner.release_connection_retention(
                    first,
                    authority=authority,
                ),
            )

        verify_owner_release_blocked()
        verify_failed_retry_blocked()

        require(
            [raw.close_count for raw in probes] == [1, 1],
            "Unexpected cleanup retry",
        )

        reference = weakref.ref(first)

        del first

        gc.collect()
        gc.collect()
        gc.collect()

        require(
            reference() is not None,
            "Failed wrapper retention lost",
        )

        require(
            owner.retained_connection_count == 1,
            "Final retention count mismatch",
        )

        require(
            owner.active_count == final_active,
            "Final token count mismatch",
        )

        require(
            owner.state == "CLEANUP_FAILED",
            "Final failure latch lost",
        )

        print("FAULT COUNT: 1", flush=True)
        print("HEALTHY DRAIN: PASS", flush=True)
        print("ADMISSION BLOCKED: PASS", flush=True)
        print("OWNER RELEASE BLOCKED: PASS", flush=True)
        print("FAILED RETRY BLOCKED: PASS", flush=True)
        print("STICKY FAILURE: PASS", flush=True)
        print("GENERIC RELEASE BLOCKED: PASS", flush=True)
        print("FAILED WRAPPER RETAINED: PASS", flush=True)
        print("SQLITE CLOSE COUNTS: 1, 1", flush=True)

        print(
            "FINAL ACTIVE:",
            final_active,
            flush=True,
        )

        print("FINAL RETAINED: 1", flush=True)

        print(
            "FINAL OWNER STATE: CLEANUP_FAILED",
            flush=True,
        )

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )

        # Intentional uncertain cleanup state.
        # Never attempt owner release or failed
        # connection cleanup during interpreter exit.

        os._exit(0)


class ManagedResourceFailureIsolationTests(
    unittest.TestCase
):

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

            final_active = (
                1 if scenario in (
                    "sqlite_before",
                    "sqlite_after",
                    "token_before",
                )
                else 0
            )

            markers = (
                "FAULT COUNT: 1",
                "HEALTHY DRAIN: PASS",
                "ADMISSION BLOCKED: PASS",
                "OWNER RELEASE BLOCKED: PASS",
                "FAILED RETRY BLOCKED: PASS",
                "STICKY FAILURE: PASS",
                "GENERIC RELEASE BLOCKED: PASS",
                "FAILED WRAPPER RETAINED: PASS",
                "SQLITE CLOSE COUNTS: 1, 1",
                f"FINAL ACTIVE: {final_active}",
                "FINAL RETAINED: 1",
                "FINAL OWNER STATE: CLEANUP_FAILED",
                f"SCENARIO PASS: {scenario}",
            )

            for marker in markers:

                self.assertIn(
                    marker,
                    result.stdout.splitlines(),
                    output,
                )

    def test_20_sqlite_close_before_effect(self):
        self.run_isolated("sqlite_before")

    def test_21_sqlite_close_after_effect(self):
        self.run_isolated("sqlite_after")

    def test_22_token_retirement_before_effect(self):
        self.run_isolated("token_before")

    def test_23_token_retirement_after_effect(self):
        self.run_isolated("token_after")

    def test_24_retention_release_before_effect(self):
        self.run_isolated("retention_before")

    def test_25_retention_release_after_effect(self):
        self.run_isolated("retention_after")


if __name__ == "__main__":

    if len(sys.argv) == 3 and sys.argv[1] == "--scenario":

        run_scenario(sys.argv[2])

    else:

        unittest.main()
