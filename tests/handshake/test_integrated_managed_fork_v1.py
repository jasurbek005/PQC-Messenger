"""Managed resource fork isolation regression tests.

Linux host research only.
Concurrent and native fork remain unsupported.
"""

import os
import sys
import time
import signal
import sqlite3
import tempfile
import subprocess
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionCleanupFailed,
)

from integrated_ownership_v1 import (
    OwnershipBusy,
    OwnershipInvalid,
    OwnershipCleanupFailed,
)

from integrated_operation_lifecycle_v1 import (
    OperationKind,
    LifecycleBusy,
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


def passed(test, description):
    print(
        f"{test}: PASS - {description}",
        flush=True,
    )


def wait_child(pid):
    deadline = time.monotonic() + 5

    while time.monotonic() < deadline:

        result, status = os.waitpid(
            pid,
            os.WNOHANG,
        )

        if result == pid:
            return os.waitstatus_to_exitcode(
                status
            )

        time.sleep(0.01)

    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)

    raise AssertionError("Fork child timeout")


def fork_child(action, expected):

    sys.stdout.flush()
    sys.stderr.flush()

    pid = os.fork()

    if pid == 0:

        try:
            action()

        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(91)

        os._exit(0)

    actual = wait_child(pid)

    require(
        actual == expected,
        f"Child exit {actual}; expected {expected}",
    )

    print(
        f"CHILD EXIT: {actual}",
        flush=True,
    )


def verify_exclusion(database):

    code = """
import sys

from integrated_database_ownership_v1 import (
    DatabaseOwnership,
)

from integrated_ownership_v1 import (
    OwnershipBusy,
)

owner = DatabaseOwnership(sys.argv[1])

try:
    owner.acquire()
except OwnershipBusy:
    print("CONTENDER BUSY", flush=True)
    sys.exit(0)
else:
    owner.close()
    sys.exit(92)
"""

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            code,
            str(database),
        ],
        cwd=Path(__file__).resolve().parent,
        capture_output=True,
        text=True,
        timeout=10,
    )

    require(
        result.returncode == 0,
        result.stdout + result.stderr,
    )

    require(
        "CONTENDER BUSY" in result.stdout,
        "Parent exclusive ownership lost",
    )


class ConnectionProbe:

    def __init__(self, raw, marker):

        self.raw = raw
        self.marker = marker
        self.parent_pid = os.getpid()
        self.close_count = 0
        self.fail_close = False

    def execute(self, *args, **kwargs):

        return self.raw.execute(
            *args,
            **kwargs,
        )

    def close(self):

        if os.getpid() != self.parent_pid:

            self.marker.write_text(
                "CHILD SQLITE CLOSE"
            )

            os._exit(93)

        self.close_count += 1

        if self.fail_close:

            raise RuntimeError(
                "Injected SQLite close failure"
            )

        self.raw.close()


def run_scenario(scenario, root):

    require(
        scenario in (
            "quiescent",
            "active",
            "failed",
        ),
        "Unknown fork scenario",
    )

    root = Path(root).resolve()
    root.chmod(0o700)

    database = root / "messenger.db"
    marker = root / "child-cleanup-marker"

    authority = object()

    owner = DatabaseOwnership(
        database,
        authority=authority,
    )

    owner.acquire(
        create=True,
        authority=authority,
    )

    if scenario == "quiescent":

        require(
            owner.active_count == 0,
            "Unexpected active tokens",
        )

        require(
            owner.retained_connection_count == 0,
            "Unexpected retained resources",
        )

        def child():

            reject(
                OwnershipInvalid,
                lambda: owner.require_held(
                    authority=authority,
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
                OwnershipInvalid,
                lambda: owner.close(
                    authority=authority,
                ),
            )

        fork_child(child, expected=0)

        passed("FK-T01", "Quiescent fork")

        passed(
            "FK-T02",
            "Inherited authority rejected",
        )

        owner.require_held(
            authority=authority,
        )

        verify_exclusion(database)

        passed(
            "FK-T03",
            "Parent exclusion preserved",
        )

        owner.close(
            authority=authority,
        )

        require(
            owner.state == "CLOSED",
            "Quiescent owner not closed",
        )

        return

    real_connect = sqlite3.connect
    probes = []

    def connect(*args, **kwargs):

        probe = ConnectionProbe(
            real_connect(*args, **kwargs),
            marker,
        )

        probes.append(probe)

        return probe

    connection = ManagedConnection(
        owner,
        authority=authority,
    )

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=connect,
    ):

        connection.open()

    require(
        len(probes) == 1,
        "SQLite probe count mismatch",
    )

    probe = probes[0]

    require(
        owner.active_count == 1,
        "Connection token missing",
    )

    require(
        owner.retained_connection_count == 1,
        "Connection retention missing",
    )

    if scenario == "failed":

        probe.fail_close = True

        reject(
            ManagedConnectionCleanupFailed,
            connection.close,
        )

        require(
            owner.state == "CLEANUP_FAILED",
            "Owner failure not latched",
        )

        require(
            connection.state == "CLEANUP_FAILED",
            "Connection failure not latched",
        )

    close_count_before = probe.close_count

    def unexpected_child():
        os._exit(94)

    fork_child(
        unexpected_child,
        expected=125,
    )

    if scenario == "active":

        passed(
            "FK-T04",
            "Active resource fork denied",
        )

    else:

        passed(
            "FK-T05",
            "Failed resource fork denied",
        )

    require(
        not marker.exists(),
        "Inherited SQLite close attempted",
    )

    require(
        probe.close_count == close_count_before,
        "Parent close count changed",
    )

    passed(
        "FK-T06",
        "No explicit probe close in child",
    )

    verify_exclusion(database)

    passed(
        "FK-T03",
        "Parent exclusion preserved",
    )

    require(
        owner.active_count == 1,
        "Parent token lost",
    )

    require(
        owner.retained_connection_count == 1,
        "Parent retention lost",
    )

    if scenario == "failed":

        require(
            owner.state == "CLEANUP_FAILED",
            "Parent failure latch lost",
        )

        require(
            connection.state == "CLEANUP_FAILED",
            "Connection failure latch lost",
        )

        reject(
            OwnershipCleanupFailed,
            lambda: owner.close(
                authority=authority,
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
            probe.close_count == close_count_before,
            "Uncertain cleanup retried",
        )

        print(
            "FAILED PARENT REMAINS FAIL-CLOSED",
            flush=True,
        )

        print(
            "SCENARIO PASS: failed",
            flush=True,
        )

        # Deliberately poisoned owner.
        # Never retry uncertain resource cleanup.
        os._exit(0)

    require(
        connection.state == "OPEN",
        "Parent connection state changed",
    )

    connection.require_open()

    cursor = probe.raw.execute("SELECT 42")

    try:

        require(
            cursor.fetchone() == (42,),
            "Parent SQLite query failed",
        )

    finally:

        cursor.close()

    passed(
        "FK-T07",
        "Parent SQLite remains usable",
    )

    reject(
        LifecycleBusy,
        lambda: owner.close(
            authority=authority,
        ),
    )

    connection.close()
    connection.close()

    require(
        probe.close_count == 1,
        "SQLite close count mismatch",
    )

    require(
        connection.state == "CLOSED",
        "Connection not closed",
    )

    require(
        owner.active_count == 0,
        "Operation token leak",
    )

    require(
        owner.retained_connection_count == 0,
        "Resource retention leak",
    )

    owner.close(
        authority=authority,
    )

    require(
        owner.state == "CLOSED",
        "Owner not closed",
    )

    contender = DatabaseOwnership(database)

    contender.acquire()
    contender.close()

    require(
        contender.state == "CLOSED",
        "Contender cleanup failed",
    )

    passed(
        "FK-T08",
        "Normal cleanup and reacquisition",
    )


@unittest.skipUnless(
    hasattr(os, "fork")
    and hasattr(os, "register_at_fork"),
    "Linux Python fork support required",
)
class ManagedForkTests(unittest.TestCase):

    def run_isolated(self, scenario, expected):

        with tempfile.TemporaryDirectory() as scratch:

            environment = os.environ.copy()

            environment["PYTHONOPTIMIZE"] = "0"

            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--scenario",
                    scenario,
                    scratch,
                ],
                cwd=Path(__file__).resolve().parent,
                env=environment,
                capture_output=True,
                text=True,
                timeout=25,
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

            for marker in expected:

                self.assertIn(
                    marker,
                    result.stdout,
                    result.stdout + result.stderr,
                )

            self.assertFalse(
                (
                    Path(scratch)
                    / "child-cleanup-marker"
                ).exists()
            )

    def test_01_quiescent_fork_isolation(self):

        self.run_isolated(
            "quiescent",
            (
                "CHILD EXIT: 0",
                "FK-T01: PASS",
                "FK-T02: PASS",
                "FK-T03: PASS",
            ),
        )

    def test_02_active_resource_fork_isolation(self):

        self.run_isolated(
            "active",
            (
                "CHILD EXIT: 125",
                "FK-T03: PASS",
                "FK-T04: PASS",
                "FK-T06: PASS",
                "FK-T07: PASS",
                "FK-T08: PASS",
            ),
        )

    def test_03_failed_resource_fork_isolation(self):

        self.run_isolated(
            "failed",
            (
                "CHILD EXIT: 125",
                "FK-T03: PASS",
                "FK-T05: PASS",
                "FK-T06: PASS",
                "FAILED PARENT REMAINS FAIL-CLOSED",
            ),
        )


if __name__ == "__main__":

    if (
        len(sys.argv) == 4
        and sys.argv[1] == "--scenario"
    ):

        run_scenario(
            sys.argv[2],
            sys.argv[3],
        )

        print(
            f"SCENARIO PASS: {sys.argv[2]}",
            flush=True,
        )

    else:

        unittest.main(verbosity=2)
