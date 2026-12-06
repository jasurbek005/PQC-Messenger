"""Managed SQLite resource retention and GC regression.

Linux host research only.
No destructor-based recovery or cleanup retry.
"""

import gc
import os
import sys
import sqlite3
import weakref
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
    OwnershipInvalid,
    OwnershipCleanupFailed,
)

from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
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


def collect():

    for _ in range(3):
        gc.collect()


def fd_snapshot():

    result = {}

    for entry in Path("/proc/self/fd").iterdir():

        try:
            result[int(entry.name)] = os.readlink(entry)
        except FileNotFoundError:
            continue

    return result


class TrackedSQLiteConnection(sqlite3.Connection):

    def close(self):

        self.close_count += 1

        if self.fail_close:

            raise RuntimeError(
                "Injected SQLite close failure"
            )

        return super().close()


def run_scenario(scenario, root):

    require(
        scenario in (
            "active",
            "failed",
            "owner_loss",
        ),
        "Unknown GC scenario",
    )

    root = Path(root).resolve()
    root.chmod(0o700)

    database = root / "messenger.db"

    collect()

    baseline_fds = fd_snapshot()

    authority = object()

    owner = DatabaseOwnership(
        database,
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

    real_connect = sqlite3.connect

    raw_refs = []

    def connect(*args, **kwargs):

        kwargs["factory"] = TrackedSQLiteConnection

        raw = real_connect(
            *args,
            **kwargs,
        )

        raw.close_count = 0
        raw.fail_close = False

        raw_refs.append(
            weakref.ref(raw)
        )

        return raw

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        new=connect,
    ):

        connection.open()

    require(
        len(raw_refs) == 1,
        "Unexpected SQLite connection count",
    )

    raw_ref = raw_refs[0]

    wrapper_ref = weakref.ref(connection)
    owner_ref = weakref.ref(owner)

    require(
        isinstance(
            raw_ref(),
            sqlite3.Connection,
        ),
        "Resource is not SQLite connection",
    )

    require(
        owner.active_count == 1,
        "Connection token missing",
    )

    require(
        owner.retained_connection_count == 1,
        "Connection retention missing",
    )

    active_fds = fd_snapshot()

    require(
        len(active_fds) > len(baseline_fds),
        "Expected active descriptors",
    )

    print(
        "BASELINE FD COUNT:",
        len(baseline_fds),
        flush=True,
    )

    print(
        "ACTIVE FD COUNT:",
        len(active_fds),
        flush=True,
    )

    if scenario == "failed":

        raw_ref().fail_close = True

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
            "Wrapper failure not latched",
        )

    del connection

    if scenario == "owner_loss":

        del owner

    collect()

    require(
        wrapper_ref() is not None,
        "Managed wrapper collected prematurely",
    )

    require(
        raw_ref() is not None,
        "SQLite resource collected prematurely",
    )

    require(
        owner_ref() is not None,
        "Owner collected prematurely",
    )

    require(
        fd_snapshot() == active_fds,
        "Descriptor set changed during GC",
    )

    if scenario == "failed":

        require(
            wrapper_ref().state == "CLEANUP_FAILED",
            "Failed wrapper state changed",
        )

        require(
            raw_ref().close_count == 1,
            "Unexpected SQLite close count",
        )

        require(
            owner.active_count == 1,
            "Failed operation token lost",
        )

        require(
            owner.retained_connection_count == 1,
            "Failed resource retention lost",
        )

        passed(
            "GC-T05",
            "Failed wrapper retained after GC",
        )

        passed(
            "GC-T06",
            "Failed SQLite resource retained after GC",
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
            wrapper_ref().close,
        )

        require(
            raw_ref().close_count == 1,
            "Uncertain cleanup retried",
        )

        require(
            owner.state == "CLEANUP_FAILED",
            "Failure latch lost",
        )

        require(
            owner.active_count == 1,
            "Failed token count changed",
        )

        require(
            owner.retained_connection_count == 1,
            "Failed retention count changed",
        )

        require(
            fd_snapshot() == active_fds,
            "Failed resource descriptors changed",
        )

        print(
            "FAILED OWNER REMAINS FAIL-CLOSED",
            flush=True,
        )

        print(
            "SCENARIO PASS: failed",
            flush=True,
        )

        # Terminate only the isolated experiment.
        # Never retry uncertain resource cleanup.
        os._exit(0)

    passed(
        "GC-T01",
        "Active wrapper retained after GC",
    )

    require(
        raw_ref().close_count == 0,
        "SQLite closed during GC",
    )

    # Test-only internal SQLite access.
    cursor = raw_ref().execute("SELECT 42")

    try:

        require(
            cursor.fetchone() == (42,),
            "Retained SQLite resource unusable",
        )

    finally:

        cursor.close()

    del cursor

    passed(
        "GC-T02",
        "Real SQLite resource retained and usable",
    )

    if scenario == "owner_loss":

        passed(
            "GC-T03",
            "Owner retained after reference loss",
        )

        owner = owner_ref()

    connection = wrapper_ref()

    connection.require_open()

    require(
        owner.active_count == 1,
        "Active token lost",
    )

    require(
        owner.retained_connection_count == 1,
        "Registry entry lost",
    )

    reject(
        LifecycleBusy,
        lambda: owner.close(
            authority=authority,
        ),
    )

    passed(
        "GC-T04",
        "Ownership release rejected",
    )

    # Temporarily retain the raw connection to verify
    # that explicit cleanup really closes it.
    raw = raw_ref()

    connection.close()
    connection.close()

    require(
        raw.close_count == 1,
        "SQLite must close exactly once",
    )

    reject(
        sqlite3.ProgrammingError,
        lambda: raw.execute("SELECT 42"),
    )

    del raw

    require(
        connection.state == "CLOSED",
        "Wrapper cleanup failed",
    )

    require(
        owner.active_count == 0,
        "Token leak after cleanup",
    )

    require(
        owner.retained_connection_count == 0,
        "Registry leak after cleanup",
    )

    del connection

    collect()

    require(
        wrapper_ref() is None,
        "Closed wrapper remains retained",
    )

    require(
        raw_ref() is None,
        "Closed SQLite resource remains retained",
    )

    passed(
        "GC-T07",
        "Successful cleanup permits collection",
    )

    owner.close(
        authority=authority,
    )

    require(
        owner.state == "CLOSED",
        "Owner cleanup failed",
    )

    del owner

    collect()

    require(
        owner_ref() is None,
        "Closed owner remains retained",
    )

    final_fds = fd_snapshot()

    print(
        "FINAL FD COUNT:",
        len(final_fds),
        flush=True,
    )

    require(
        final_fds == baseline_fds,
        (
            f"Descriptor mismatch: "
            f"baseline={baseline_fds}; "
            f"final={final_fds}"
        ),
    )

    passed(
        "GC-T08",
        "SQLite and ownership FD baseline restored",
    )

    print(
        f"SCENARIO PASS: {scenario}",
        flush=True,
    )


@unittest.skipUnless(
    sys.platform.startswith("linux")
    and Path("/proc/self/fd").is_dir(),
    "Linux procfs required",
)
class ManagedResourceGCTests(unittest.TestCase):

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

            diagnostics = (
                result.stdout + result.stderr
            )

            self.assertEqual(
                result.returncode,
                0,
                diagnostics,
            )

            self.assertIn(
                f"SCENARIO PASS: {scenario}",
                result.stdout,
                diagnostics,
            )

            for marker in expected:

                self.assertIn(
                    marker,
                    result.stdout,
                    diagnostics,
                )

    def test_01_active_resource_gc_retention(self):

        self.run_isolated(
            "active",
            (
                "GC-T01: PASS",
                "GC-T02: PASS",
                "GC-T04: PASS",
                "GC-T07: PASS",
                "GC-T08: PASS",
            ),
        )

    def test_02_failed_resource_gc_retention(self):

        self.run_isolated(
            "failed",
            (
                "GC-T05: PASS",
                "GC-T06: PASS",
                "FAILED OWNER REMAINS FAIL-CLOSED",
            ),
        )

    def test_03_owner_reference_loss(self):

        self.run_isolated(
            "owner_loss",
            (
                "GC-T01: PASS",
                "GC-T02: PASS",
                "GC-T03: PASS",
                "GC-T04: PASS",
                "GC-T07: PASS",
                "GC-T08: PASS",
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

    else:

        unittest.main(verbosity=2)
