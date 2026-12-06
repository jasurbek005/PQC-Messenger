"""Nested managed connection cleanup regression tests.

Linux host research only.

Verify rejection before cleanup entry separately
from uncertain resource cleanup after entry.
"""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import integrated_managed_connection_v1 as module

from integrated_database_ownership_v1 import DatabaseOwnership

from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionCleanupFailed,
)

from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
)

from integrated_ownership_v1 import (
    OwnershipInvalid,
    OwnershipCleanupFailed,
)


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


def nested_probe(root, scenario):

    authority = object()

    owner = DatabaseOwnership(
        root / "nested.db",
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

    events = []
    original_connect = sqlite3.connect

    class SecondProbe:

        def __init__(self, raw):
            self.raw = raw

        def execute(self, *args, **kwargs):
            return self.raw.execute(*args, **kwargs)

        def close(self):
            events.append("second_close")
            self.raw.close()

    class FirstProbe:

        def __init__(self, raw):
            self.raw = raw

        def execute(self, *args, **kwargs):
            return self.raw.execute(*args, **kwargs)

        def close(self):

            events.append("first_close_attempt")

            require(
                first.state == "CLOSING",
                "Outer connection must be closing",
            )

            require(
                second.state == "OPEN",
                "Nested connection must be open",
            )

            require(
                owner.active_count == 2,
                "Both tokens must remain active",
            )

            reject(LifecycleBusy, second.close)

            require(
                second.state == "OPEN",
                "Rejected cleanup changed state",
            )

            require(
                owner.state == "HELD",
                "Rejected cleanup poisoned owner",
            )

            require(
                owner.active_count == 2,
                "Rejected cleanup retired token",
            )

            require(
                "second_close" not in events,
                "Rejected cleanup touched SQLite",
            )

            if scenario == "outer_failure":

                events.append("injected_failure")

                raise OSError(
                    "Injected outer close failure"
                )

            self.raw.close()

            events.append("first_close_completed")

    with patch.object(
        module.sqlite3,
        "connect",
        side_effect=lambda *a, **k: SecondProbe(
            original_connect(*a, **k)
        ),
    ):
        second.open()

    with patch.object(
        module.sqlite3,
        "connect",
        side_effect=lambda *a, **k: FirstProbe(
            original_connect(*a, **k)
        ),
    ):
        first.open()

    require(
        owner.active_count == 2,
        "Initial token count mismatch",
    )

    if scenario == "normal_nested":

        first.close()

        require(
            first.state == "CLOSED",
            "Outer cleanup failed",
        )

        require(
            second.state == "OPEN",
            "Nested connection state lost",
        )

        require(
            owner.state == "HELD",
            "Owner unexpectedly invalidated",
        )

        require(
            owner.active_count == 1,
            "Nested token lost",
        )

        second.require_open()

        reject(
            LifecycleBusy,
            lambda: owner.close(
                authority=authority
            ),
        )

        second.close()

        require(
            second.state == "CLOSED",
            "Deferred cleanup failed",
        )

        require(
            owner.active_count == 0,
            "Token leak after deferred cleanup",
        )

        second.close()

        require(
            events.count("second_close") == 1,
            "SQLite close repeated",
        )

        third = ManagedConnection(
            owner,
            authority=authority,
        )

        third.open()
        third.require_open()
        third.close()

        require(
            owner.active_count == 0,
            "New connection token leaked",
        )

        owner.close(authority=authority)

        require(
            owner.state == "CLOSED",
            "Owner release failed",
        )

    elif scenario == "outer_failure":

        reject(
            ManagedConnectionCleanupFailed,
            first.close,
        )

        require(
            first.state == "CLEANUP_FAILED",
            "Outer failure not recorded",
        )

        require(
            second.state == "OPEN",
            "Nested connection state corrupted",
        )

        require(
            owner.state == "CLEANUP_FAILED",
            "Owner failure not recorded",
        )

        require(
            owner.active_count == 2,
            "Active token count changed",
        )

        reject(
            OwnershipInvalid,
            second.require_open,
        )

        for kind in OperationKind:

            reject(
                OwnershipInvalid,
                lambda: owner.begin_operation(
                    kind,
                    authority=authority,
                ),
            )

        third = ManagedConnection(
            owner,
            authority=authority,
        )

        with patch.object(
            module.sqlite3,
            "connect",
        ) as forbidden_connect:

            reject(
                OwnershipInvalid,
                third.open,
            )

            forbidden_connect.assert_not_called()

        reject(
            OwnershipCleanupFailed,
            lambda: owner.close(
                authority=authority
            ),
        )

        second.close()

        require(
            second.state == "CLOSED",
            "Healthy resource drain failed",
        )

        require(
            owner.active_count == 1,
            "Failed resource token lost",
        )

        require(
            owner.state == "CLEANUP_FAILED",
            "Sticky failure unexpectedly cleared",
        )

        require(
            events.count("second_close") == 1,
            "Healthy SQLite close count mismatch",
        )

        reject(
            ManagedConnectionCleanupFailed,
            first.close,
        )

        require(
            events.count("first_close_attempt") == 1,
            "Uncertain cleanup was retried",
        )

        reject(
            OwnershipCleanupFailed,
            lambda: owner.close(
                authority=authority
            ),
        )

    else:
        raise ValueError("Unknown scenario")

    print("EVENTS:", events, flush=True)


class NestedCleanupTests(unittest.TestCase):

    def run_probe(self, scenario):

        with tempfile.TemporaryDirectory(
            prefix="pqc-nested-regression-"
        ) as directory:

            root = Path(directory).resolve()
            root.chmod(0o700)

            result = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    str(Path(__file__).resolve()),
                    "--probe",
                    scenario,
                    str(root),
                ],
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

    def test_01_nested_rejection_and_deferred_cleanup(self):

        self.run_probe("normal_nested")

    def test_02_nested_rejection_and_outer_failure(self):

        self.run_probe("outer_failure")


if __name__ == "__main__":

    if len(sys.argv) == 4 and sys.argv[1] == "--probe":

        scenario = sys.argv[2]
        root = Path(sys.argv[3]).resolve()

        nested_probe(root, scenario)

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )

        sys.stdout.flush()
        sys.stderr.flush()

        # Do not retry uncertain cleanup.
        # Isolate deliberate fault fixtures.
        os._exit(0)

    unittest.main(verbosity=2)
