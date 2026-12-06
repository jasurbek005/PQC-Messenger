"""Managed SQLite acquisition uncertainty regression tests."""

import os
import subprocess
import sys
import tempfile
import unittest


CHILD = r'''
import os
import sys
import sqlite3
from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionError,
    ManagedConnectionCleanupFailed,
)
from integrated_operation_lifecycle_v1 import OperationKind
from integrated_ownership_v1 import (
    OwnershipInvalid,
    OwnershipCleanupFailed,
)

scenario = sys.argv[1]
root = Path(sys.argv[2])

authority = object()

owner = DatabaseOwnership(
    root / "probe.db",
    authority=authority,
)

owner.acquire(
    create=True,
    authority=authority,
)

healthy = ManagedConnection(
    owner,
    authority=authority,
)

failed = ManagedConnection(
    owner,
    authority=authority,
)

real_connect = sqlite3.connect
raw_handles = []
tokens = []
fault_calls = []


class SQLiteProbe(sqlite3.Connection):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.close_count = 0

    def close(self):
        self.close_count += 1
        return super().close()


def create_raw(*args, **kwargs):
    kwargs["factory"] = SQLiteProbe
    raw = real_connect(*args, **kwargs)
    raw_handles.append(raw)
    return raw


original_begin = owner.begin_connection_operation


def capture_token(resource, *, authority, permit=None):
    token = original_begin(
        resource,
        authority=authority,
        permit=permit,
    )
    tokens.append((resource, token))
    return token


def reject(expected, operation):
    try:
        operation()
    except expected:
        return

    raise AssertionError(
        f"Expected {expected.__name__}"
    )


def snapshot():
    return (
        owner.state,
        owner.active_count,
        owner.retained_connection_count,
        healthy.state,
        failed.state,
        tuple(r.close_count for r in raw_handles),
    )


def reject_unchanged(expected, operation):
    before = snapshot()
    reject(expected, operation)
    assert snapshot() == before


def verify_live(raw):
    cursor = raw.execute("SELECT 42")
    try:
        assert cursor.fetchone() == (42,)
    finally:
        cursor.close()


with patch.object(
    owner,
    "begin_connection_operation",
    side_effect=capture_token,
):
    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=create_raw,
    ):
        healthy.open()

    assert owner.active_count == 1
    assert owner.retained_connection_count == 1

    errors = {
        "T01": sqlite3.OperationalError,
        "T02": sqlite3.OperationalError,
        "T03": RuntimeError,
        "T04": KeyboardInterrupt,
    }

    expected = errors[scenario]
    injected = expected(
        "Injected acquisition uncertainty"
    )

    def fault_connect(*args, **kwargs):
        fault_calls.append(scenario)

        assert owner.state == "HELD"
        assert failed.state == "OPENING"
        assert owner.active_count == 2
        assert owner.retained_connection_count == 2

        if scenario != "T01":
            raw = create_raw(*args, **kwargs)
            verify_live(raw)

        raise injected

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=fault_connect,
    ):
        try:
            failed.open()
        except expected as exc:
            assert exc is injected
        else:
            raise AssertionError(
                "Acquisition exception not propagated"
            )

assert fault_calls == [scenario]
assert len(tokens) == 2
assert tokens[0][0] is healthy
assert tokens[1][0] is failed
assert tokens[0][1] is not tokens[1][1]

failed_token = tokens[1][1]

expected_raw_count = 1 if scenario == "T01" else 2

assert len(raw_handles) == expected_raw_count

assert snapshot() == (
    "CLEANUP_FAILED",
    2,
    2,
    "OPEN",
    "CLEANUP_FAILED",
    (0,) * expected_raw_count,
)

print("FAILURE LATCH: PASS")
print("TOKEN PRESERVATION: PASS")
print("RETENTION PRESERVATION: PASS")
print("EXCEPTION IDENTITY: PASS")

reject_unchanged(
    OwnershipCleanupFailed,
    lambda: owner.close(authority=authority),
)

reject_unchanged(
    OwnershipInvalid,
    lambda: owner.require_held(authority=authority),
)

for kind in OperationKind:
    reject_unchanged(
        OwnershipInvalid,
        lambda: owner.begin_operation(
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

reject_unchanged(
    ManagedConnectionCleanupFailed,
    failed.close,
)

reject_unchanged(
    ManagedConnectionError,
    failed.open,
)

reject_unchanged(
    OwnershipInvalid,
    healthy.require_open,
)

reject_unchanged(
    OwnershipInvalid,
    lambda: owner.finish_operation(
        failed_token,
        authority=authority,
    ),
)

reject_unchanged(
    OwnershipInvalid,
    lambda: owner.finish_connection_operation(
        failed,
        failed_token,
        authority=authority,
    ),
)

print("ADMISSION BLOCKED: PASS")
print("OWNER RELEASE BLOCKED: PASS")
print("FAILED RETRY BLOCKED: PASS")
print("TOKEN RETIREMENT BLOCKED: PASS")

if scenario != "T01":
    verify_live(raw_handles[1])
    assert raw_handles[1].close_count == 0
    print("UNRETURNED SQLITE HANDLE: LIVE")

healthy.close()
healthy.close()

assert snapshot() == (
    "CLEANUP_FAILED",
    1,
    1,
    "CLOSED",
    "CLEANUP_FAILED",
    (1,) if scenario == "T01" else (1, 0),
)

reject(
    sqlite3.ProgrammingError,
    lambda: raw_handles[0].execute("SELECT 42"),
)

print("HEALTHY RESOURCE DRAIN: PASS")

reject_unchanged(
    OwnershipCleanupFailed,
    lambda: owner.close(authority=authority),
)

reject_unchanged(
    ManagedConnectionCleanupFailed,
    failed.close,
)

if scenario != "T01":
    verify_live(raw_handles[1])
    raw_handles[1].close()

    assert raw_handles[1].close_count == 1

    reject(
        sqlite3.ProgrammingError,
        lambda: raw_handles[1].execute("SELECT 42"),
    )

    print("INSTRUMENTATION HANDLE CLEANUP: PASS")

assert owner.state == "CLEANUP_FAILED"
assert owner.active_count == 1
assert owner.retained_connection_count == 1
assert failed.state == "CLEANUP_FAILED"

reject_unchanged(
    OwnershipCleanupFailed,
    lambda: owner.close(authority=authority),
)

print("STICKY FAILURE: PASS")
print("FINAL ACTIVE: 1")
print("FINAL RETAINED: 1")
print("FINAL OWNER: CLEANUP_FAILED")
print(f"SCENARIO PASS: {scenario}", flush=True)

# The failed owner must not be reset or released.
# Terminate only the isolated research subprocess.
os._exit(0)
'''


REQUIRED_MARKERS = (
    "FAILURE LATCH: PASS",
    "TOKEN PRESERVATION: PASS",
    "RETENTION PRESERVATION: PASS",
    "EXCEPTION IDENTITY: PASS",
    "ADMISSION BLOCKED: PASS",
    "OWNER RELEASE BLOCKED: PASS",
    "FAILED RETRY BLOCKED: PASS",
    "TOKEN RETIREMENT BLOCKED: PASS",
    "HEALTHY RESOURCE DRAIN: PASS",
    "STICKY FAILURE: PASS",
    "FINAL ACTIVE: 1",
    "FINAL RETAINED: 1",
    "FINAL OWNER: CLEANUP_FAILED",
)


def fd_snapshot():
    result = {}

    for fd in os.listdir("/proc/self/fd"):
        try:
            result[int(fd)] = os.readlink(
                f"/proc/self/fd/{fd}"
            )
        except FileNotFoundError:
            continue

    return result


class AcquisitionUncertaintyTests(unittest.TestCase):

    def run_scenario(self, scenario):
        before = fd_snapshot()

        env = os.environ.copy()
        env["PYTHONOPTIMIZE"] = "0"
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        with tempfile.TemporaryDirectory(
            prefix="pqc-g02-"
        ) as root:

            os.chmod(root, 0o700)

            result = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    CHILD,
                    scenario,
                    root,
                ],
                capture_output=True,
                text=True,
                timeout=25,
                env=env,
            )

        after = fd_snapshot()

        diagnostic = (
            f"Scenario: {scenario}\n"
            f"Return code: {result.returncode}\n"
            f"STDOUT:\n{result.stdout}\n"
            f"STDERR:\n{result.stderr}"
        )

        self.assertEqual(
            result.returncode,
            0,
            diagnostic,
        )

        lines = result.stdout.splitlines()

        for marker in REQUIRED_MARKERS:
            self.assertEqual(
                lines.count(marker),
                1,
                diagnostic,
            )

        self.assertEqual(
            lines.count(f"SCENARIO PASS: {scenario}"),
            1,
            diagnostic,
        )

        for marker in (
            "UNRETURNED SQLITE HANDLE: LIVE",
            "INSTRUMENTATION HANDLE CLEANUP: PASS",
        ):
            self.assertEqual(
                lines.count(marker),
                0 if scenario == "T01" else 1,
                diagnostic,
            )

        self.assertEqual(
            before,
            after,
            "Parent descriptor snapshot changed",
        )

    def test_01_before_effect_operational_error(self):
        self.run_scenario("T01")

    def test_02_after_effect_operational_error(self):
        self.run_scenario("T02")

    def test_03_after_effect_runtime_error(self):
        self.run_scenario("T03")

    def test_04_after_effect_keyboard_interrupt(self):
        self.run_scenario("T04")



ADDITIONAL_CHILD = r"""
import gc
import os
import sqlite3
import subprocess
import sys
import weakref

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionCleanupFailed,
)
from integrated_ownership_v1 import (
    OwnershipInvalid,
    OwnershipCleanupFailed,
)

scenario = sys.argv[1]
database = Path(sys.argv[2]) / "probe.db"

authority = object()

owner = DatabaseOwnership(
    database,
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

real_connect = sqlite3.connect
raws = []
tokens = []

injected = sqlite3.OperationalError(
    "Injected acquisition failure"
)


class SQLiteProbe(sqlite3.Connection):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.close_count = 0

    def close(self):
        self.close_count += 1
        return super().close()

    def execute(self, sql, *args, **kwargs):
        if (
            scenario == "T08"
            and sql.startswith("PRAGMA")
        ):
            raise injected

        return super().execute(
            sql, *args, **kwargs
        )


def connect(*args, **kwargs):
    kwargs["factory"] = SQLiteProbe
    raw = real_connect(*args, **kwargs)
    raws.append(raw)
    return raw


def fault_connect(*args, **kwargs):
    raw = connect(*args, **kwargs)

    cursor = raw.execute("SELECT 42")
    assert cursor.fetchone() == (42,)
    cursor.close()

    raise injected


original_begin = owner.begin_connection_operation


def begin(resource, *, authority, permit=None):
    token = original_begin(
        resource,
        authority=authority,
        permit=permit,
    )
    tokens.append(token)
    return token


def reject(expected, operation):
    try:
        operation()
    except expected:
        return

    raise AssertionError(
        f"Expected {expected.__name__}"
    )


def snapshot():
    return (
        owner.state,
        owner.active_count,
        owner.retained_connection_count,
        first.state,
        second.state,
        tuple(raw.close_count for raw in raws),
    )


def reject_unchanged(expected, operation):
    before = snapshot()
    reject(expected, operation)
    assert snapshot() == before


def verify_closed(raw):
    reject(
        sqlite3.ProgrammingError,
        lambda: raw.execute("SELECT 42"),
    )


if scenario == "T08":

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=connect,
    ):
        try:
            first.open()
        except sqlite3.OperationalError as exc:
            assert exc is injected
        else:
            raise AssertionError(
                "PRAGMA failure not propagated"
            )

    assert len(raws) == 1
    assert raws[0].close_count == 1

    verify_closed(raws[0])

    assert first.state == "CLOSED"
    assert owner.state == "HELD"
    assert owner.active_count == 0
    assert owner.retained_connection_count == 0

    first.close()
    assert raws[0].close_count == 1

    # The known-handle cleanup must leave
    # the owner available for another connection.
    second.open()
    assert second.state == "OPEN"
    second.close()

    assert owner.active_count == 0
    assert owner.retained_connection_count == 0

    owner.close(authority=authority)
    assert owner.state == "CLOSED"

    print("KNOWN HANDLE CLOSED EXACTLY ONCE: PASS")
    print("OWNER REMAINS USABLE: PASS")
    print("SCENARIO PASS: T08", flush=True)

    sys.exit(0)


with patch.object(
    owner,
    "begin_connection_operation",
    side_effect=begin,
):
    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=connect,
    ):
        first.open()

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=fault_connect,
    ):
        try:
            second.open()
        except sqlite3.OperationalError as exc:
            assert exc is injected
        else:
            raise AssertionError(
                "Acquisition failure not propagated"
            )


assert len(tokens) == 2
assert tokens[0] is not tokens[1]
assert len(raws) == 2

assert snapshot() == (
    "CLEANUP_FAILED",
    2,
    2,
    "OPEN",
    "CLEANUP_FAILED",
    (0, 0),
)


if scenario == "T05":

    for resource, token in (
        (first, tokens[1]),
        (second, tokens[0]),
        (second, tokens[1]),
    ):
        reject_unchanged(
            OwnershipInvalid,
            lambda: owner.finish_connection_operation(
                resource,
                token,
                authority=authority,
            ),
        )

    reject_unchanged(
        OwnershipInvalid,
        lambda: owner.finish_operation(
            tokens[1],
            authority=authority,
        ),
    )

    print("CROSS RESOURCE RETIREMENT BLOCKED: PASS")


first.close()
first.close()

assert snapshot() == (
    "CLEANUP_FAILED",
    1,
    1,
    "CLOSED",
    "CLEANUP_FAILED",
    (1, 0),
)

verify_closed(raws[0])

reject_unchanged(
    OwnershipCleanupFailed,
    lambda: owner.close(authority=authority),
)

reject_unchanged(
    ManagedConnectionCleanupFailed,
    second.close,
)


if scenario == "T06":

    reference = weakref.ref(second)

    del second

    for _ in range(3):
        gc.collect()

    assert reference() is not None
    assert reference().state == "CLEANUP_FAILED"

    assert owner.active_count == 1
    assert owner.retained_connection_count == 1

    reject(
        ManagedConnectionCleanupFailed,
        reference().close,
    )

    print("FAILED RESOURCE SURVIVES GC: PASS")


if scenario == "T07":

    contender = r'''
import sys
from pathlib import Path

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_ownership_v1 import OwnershipBusy

owner = DatabaseOwnership(Path(sys.argv[1]))

try:
    owner.acquire(create=False)
except OwnershipBusy:
    print("INDEPENDENT OWNERSHIP BLOCKED", flush=True)
else:
    owner.close()
    raise AssertionError(
        "Independent process acquired failed owner database"
    )
'''

    result = subprocess.run(
        [
            sys.executable,
            "-u",
            "-c",
            contender,
            str(database),
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, (
        result.stdout,
        result.stderr,
    )

    assert result.stdout.splitlines().count(
        "INDEPENDENT OWNERSHIP BLOCKED"
    ) == 1

    print("INDEPENDENT PROCESS EXCLUSION: PASS")


# Only test instrumentation has the unreturned handle.
cursor = raws[1].execute("SELECT 42")
assert cursor.fetchone() == (42,)
cursor.close()

raws[1].close()
assert raws[1].close_count == 1
verify_closed(raws[1])

assert owner.state == "CLEANUP_FAILED"
assert owner.active_count == 1
assert owner.retained_connection_count == 1

reject(
    OwnershipCleanupFailed,
    lambda: owner.close(authority=authority),
)

print("STICKY FAILURE: PASS")
print("HEALTHY RESOURCE DRAIN: PASS")
print(f"SCENARIO PASS: {scenario}", flush=True)

os._exit(0)
"""


class AdditionalAcquisitionTests(unittest.TestCase):

    def run_additional(self, scenario, marker):
        before = fd_snapshot()

        env = os.environ.copy()
        env["PYTHONOPTIMIZE"] = "0"
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        with tempfile.TemporaryDirectory(
            prefix="pqc-g02-additional-"
        ) as root:
            os.chmod(root, 0o700)

            result = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    ADDITIONAL_CHILD,
                    scenario,
                    root,
                ],
                capture_output=True,
                text=True,
                timeout=30,
                env=env,
            )

        diagnostic = (
            result.stdout + "\\n" + result.stderr
        )

        self.assertEqual(
            result.returncode, 0, diagnostic
        )

        lines = result.stdout.splitlines()

        required = [
            marker,
            f"SCENARIO PASS: {scenario}",
        ]

        if scenario == "T08":
            required.append(
                "OWNER REMAINS USABLE: PASS"
            )
        else:
            required.extend([
                "STICKY FAILURE: PASS",
                "HEALTHY RESOURCE DRAIN: PASS",
            ])

        for item in required:
            self.assertEqual(
                lines.count(item), 1, diagnostic
            )

        self.assertEqual(before, fd_snapshot())

    def test_05_token_retirement_isolation(self):
        self.run_additional(
            "T05",
            "CROSS RESOURCE RETIREMENT BLOCKED: PASS",
        )

    def test_06_failed_resource_gc_retention(self):
        self.run_additional(
            "T06",
            "FAILED RESOURCE SURVIVES GC: PASS",
        )

    def test_07_independent_process_exclusion(self):
        self.run_additional(
            "T07",
            "INDEPENDENT PROCESS EXCLUSION: PASS",
        )

    def test_08_known_handle_pragma_failure(self):
        self.run_additional(
            "T08",
            "KNOWN HANDLE CLOSED EXACTLY ONCE: PASS",
        )


if __name__ == "__main__":
    unittest.main()
