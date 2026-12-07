"""Permanent acquisition guard isolation tests.

Linux research only. No production or recovery authorization.
"""

import os
import sqlite3
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_operation_lifecycle_v1 import LifecycleBusy


class AcquisitionGuardTests(unittest.TestCase):


    def _probe_initialization_rejection(self, operation):
        from integrated_ownership_v1 import OwnershipInvalid

        fd_before = len(os.listdir("/proc/self/fd"))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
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

            resource = ManagedConnection(
                owner,
                authority=authority,
            )

            real_connect = sqlite3.connect
            original_begin = owner.begin_connection_operation

            captured = {}
            observations = []

            def begin(*args, **kwargs):
                token = original_begin(*args, **kwargs)
                captured["token"] = token
                captured["permit"] = kwargs["permit"]
                return token

            def snapshot():
                return (
                    owner.state,
                    owner.active_count,
                    owner.retained_connection_count,
                    resource.state,
                    resource._ManagedConnection__connection,
                    resource._ManagedConnection__token,
                    resource._ManagedConnection__retained,
                    owner._DatabaseOwnership__acquisition_resource,
                    owner._DatabaseOwnership__acquisition_phase,
                    owner._DatabaseOwnership__acquisition_step_busy,
                    owner._DatabaseOwnership__cleanup_in_progress,
                )

            def connect(*args, **kwargs):
                before = snapshot()

                self.assertEqual(owner.state, "HELD")
                self.assertEqual(resource.state, "OPENING")
                self.assertEqual(owner.active_count, 1)
                self.assertEqual(owner.retained_connection_count, 1)

                self.assertEqual(
                    owner._DatabaseOwnership__acquisition_phase,
                    "INITIALIZING",
                )

                self.assertFalse(
                    owner._DatabaseOwnership__acquisition_step_busy
                )

                self.assertIsNone(
                    resource._ManagedConnection__connection
                )

                permit = captured["permit"]

                with self.assertRaises(OwnershipInvalid):
                    if operation == "forged_token":
                        owner.require_connection_operation(
                            resource,
                            object(),
                            authority=authority,
                            permit=permit,
                        )

                    elif operation == "premature_failure":
                        owner.mark_managed_resource_failure(
                            resource,
                            authority=authority,
                            permit=permit,
                        )

                    elif operation == "premature_cleanup":
                        with owner.connection_cleanup(
                            resource=resource,
                            authority=authority,
                            permit=permit,
                        ):
                            self.fail("Unauthorized cleanup entered")

                    else:
                        self.fail("Unknown probe")

                self.assertEqual(snapshot(), before)

                self.assertIs(
                    resource._ManagedConnection__token,
                    captured["token"],
                )

                observations.append(operation)

                return real_connect(*args, **kwargs)

            with patch.object(
                owner,
                "begin_connection_operation",
                new=begin,
            ), patch(
                "integrated_managed_connection_v1.sqlite3.connect",
                new=connect,
            ):
                resource.open()

            self.assertEqual(observations, [operation])
            self.assertEqual(resource.state, "OPEN")
            self.assertEqual(owner.state, "HELD")

            self.assertIsNone(
                owner._DatabaseOwnership__acquisition_resource
            )

            self.assertFalse(
                owner._DatabaseOwnership__acquisition_step_busy
            )

            raw = resource._ManagedConnection__connection

            cursor = raw.execute("SELECT 42")

            try:
                self.assertEqual(cursor.fetchone(), (42,))
            finally:
                cursor.close()

            resource.close()
            resource.close()

            self.assertEqual(resource.state, "CLOSED")

            with self.assertRaises(sqlite3.ProgrammingError):
                raw.execute("SELECT 42")

            self.assertEqual(owner.active_count, 0)
            self.assertEqual(owner.retained_connection_count, 0)

            owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")

        fd_after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(fd_after, fd_before)

        print(
            "\nAG PROBE:",
            operation,
            "FD:",
            fd_before,
            "->",
            fd_after,
        )

    def test_01_forged_token_rejection(self):
        self._probe_initialization_rejection("forged_token")

    def test_02_premature_failure_latch(self):
        self._probe_initialization_rejection("premature_failure")

    def test_03_premature_cleanup_rejection(self):
        self._probe_initialization_rejection("premature_cleanup")


    def _probe_acquisition_reentry(self, stage):
        fd_before = len(os.listdir("/proc/self/fd"))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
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

            resource = ManagedConnection(
                owner,
                authority=authority,
            )

            captured = {}
            observations = []

            original_retain = owner.retain_connection
            original_begin = owner.begin_connection_operation

            original_validator = (
                resource._require_retention_admission
            )

            inner_begin = owner._owner.begin_operation

            def snapshot():
                return (
                    owner.state,
                    owner.active_count,
                    owner.retained_connection_count,
                    resource.state,
                    resource._ManagedConnection__connection,
                    resource._ManagedConnection__token,
                    resource._ManagedConnection__retained,
                    owner._DatabaseOwnership__acquisition_resource,
                    owner._DatabaseOwnership__acquisition_phase,
                    owner._DatabaseOwnership__acquisition_step_busy,
                    owner._DatabaseOwnership__cleanup_in_progress,
                    dict(
                        owner._DatabaseOwnership__retained_connections
                    ),
                    dict(
                        owner._DatabaseOwnership__connection_tokens
                    ),
                )

            def retain(*args, **kwargs):
                captured["permit"] = kwargs["permit"]
                return original_retain(*args, **kwargs)

            def begin(*args, **kwargs):
                captured["permit"] = kwargs["permit"]

                token = original_begin(*args, **kwargs)

                captured["token"] = token

                return token

            def reject(label, operation):
                before = snapshot()

                self.assertTrue(
                    owner._DatabaseOwnership__acquisition_step_busy
                )

                with self.assertRaises(LifecycleBusy):
                    operation(
                        resource,
                        authority=authority,
                        permit=captured["permit"],
                    )

                self.assertEqual(snapshot(), before)

                observations.append(label)

            def retention_validator(*args, **kwargs):
                if stage == "retention":
                    self.assertEqual(
                        owner._DatabaseOwnership__acquisition_phase,
                        "RETAINING",
                    )

                    self.assertEqual(owner.active_count, 0)
                    self.assertEqual(
                        owner.retained_connection_count, 0
                    )

                    reject("retention_before", owner.retain_connection)

                result = original_validator(*args, **kwargs)

                if stage == "retention":
                    reject("retention_after", owner.retain_connection)

                return result

            def issuance_callback(*args, **kwargs):
                if stage == "issuance":
                    self.assertEqual(
                        owner._DatabaseOwnership__acquisition_phase,
                        "INITIALIZING",
                    )

                    self.assertEqual(owner.active_count, 0)

                    reject(
                        "issuance_before",
                        owner.begin_connection_operation,
                    )

                token = inner_begin(*args, **kwargs)

                if stage == "issuance":
                    self.assertEqual(owner.active_count, 1)

                    captured["inner_token"] = token

                    reject(
                        "issuance_after",
                        owner.begin_connection_operation,
                    )

                return token

            with patch.object(
                owner,
                "retain_connection",
                new=retain,
            ), patch.object(
                owner,
                "begin_connection_operation",
                new=begin,
            ), patch.object(
                resource,
                "_require_retention_admission",
                new=retention_validator,
            ), patch.object(
                owner._owner,
                "begin_operation",
                new=issuance_callback,
            ):
                resource.open()

            self.assertEqual(
                observations,
                [stage + "_before", stage + "_after"],
            )

            self.assertEqual(owner.state, "HELD")
            self.assertEqual(resource.state, "OPEN")
            self.assertEqual(owner.active_count, 1)
            self.assertEqual(owner.retained_connection_count, 1)

            self.assertIs(
                resource._ManagedConnection__token,
                captured["token"],
            )

            self.assertIs(
                owner._DatabaseOwnership__connection_tokens[
                    id(resource)
                ],
                captured["token"],
            )

            if stage == "issuance":
                self.assertIs(
                    captured["inner_token"],
                    captured["token"],
                )

            self.assertIsNone(
                owner._DatabaseOwnership__acquisition_resource
            )

            self.assertFalse(
                owner._DatabaseOwnership__acquisition_step_busy
            )

            self.assertFalse(
                owner._DatabaseOwnership__cleanup_in_progress
            )

            raw = resource._ManagedConnection__connection

            cursor = raw.execute("SELECT 42")

            try:
                self.assertEqual(cursor.fetchone(), (42,))
            finally:
                cursor.close()

            resource.close()
            resource.close()

            self.assertEqual(resource.state, "CLOSED")

            with self.assertRaises(sqlite3.ProgrammingError):
                raw.execute("SELECT 42")

            self.assertEqual(owner.active_count, 0)
            self.assertEqual(owner.retained_connection_count, 0)

            owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")

        fd_after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(fd_before, fd_after)

        print(
            "\nAG REENTRY:",
            stage,
            "FD:",
            fd_before,
            "->",
            fd_after,
        )

    def test_04_retention_reentrancy(self):
        self._probe_acquisition_reentry("retention")

    def test_05_token_issuance_reentrancy(self):
        self._probe_acquisition_reentry("issuance")


    def _probe_verification_reentry(self, target_final):
        fd_before = len(os.listdir("/proc/self/fd"))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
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

            resource = ManagedConnection(
                owner,
                authority=authority,
            )

            original_verify = owner.require_connection_operation
            inner_verify = owner._owner.require_operation

            captured = {}
            observations = []
            verified = []

            def snapshot():
                return (
                    owner.state,
                    owner.active_count,
                    owner.retained_connection_count,
                    resource.state,
                    resource._ManagedConnection__connection,
                    resource._ManagedConnection__token,
                    resource._ManagedConnection__retained,
                    owner._DatabaseOwnership__acquisition_resource,
                    owner._DatabaseOwnership__acquisition_phase,
                    owner._DatabaseOwnership__acquisition_step_busy,
                    owner._DatabaseOwnership__cleanup_in_progress,
                    dict(
                        owner._DatabaseOwnership__retained_connections
                    ),
                    dict(
                        owner._DatabaseOwnership__connection_tokens
                    ),
                )

            def verify(current_resource, token, **kwargs):
                self.assertIs(current_resource, resource)

                captured["permit"] = kwargs["permit"]
                captured["token"] = token
                captured["final"] = kwargs.get("final", False)

                result = original_verify(
                    current_resource,
                    token,
                    **kwargs,
                )

                verified.append(captured["final"])

                expected = (
                    "PUBLISHING"
                    if captured["final"]
                    else "VERIFYING"
                )

                self.assertEqual(
                    owner._DatabaseOwnership__acquisition_phase,
                    expected,
                )

                return result

            def reject(label):
                before = snapshot()

                self.assertTrue(
                    owner._DatabaseOwnership__acquisition_step_busy
                )

                self.assertEqual(owner.state, "HELD")
                self.assertEqual(resource.state, "OPENING")
                self.assertEqual(owner.active_count, 1)
                self.assertEqual(owner.retained_connection_count, 1)

                with self.assertRaises(LifecycleBusy):
                    original_verify(
                        resource,
                        captured["token"],
                        authority=authority,
                        permit=captured["permit"],
                        final=captured["final"],
                    )

                self.assertEqual(snapshot(), before)

                observations.append(label)

            def inner_callback(token, *args, **kwargs):
                self.assertIs(token, captured["token"])

                selected = captured["final"] == target_final

                if selected:
                    expected = (
                        "VERIFYING"
                        if target_final
                        else "INITIALIZING"
                    )

                    self.assertEqual(
                        owner._DatabaseOwnership__acquisition_phase,
                        expected,
                    )

                    reject("before")

                result = inner_verify(token, *args, **kwargs)

                if selected:
                    reject("after")

                return result

            with patch.object(
                owner,
                "require_connection_operation",
                new=verify,
            ), patch.object(
                owner._owner,
                "require_operation",
                new=inner_callback,
            ):
                resource.open()

            self.assertEqual(observations, ["before", "after"])
            self.assertEqual(verified, [False, True])

            self.assertEqual(resource.state, "OPEN")
            self.assertEqual(owner.state, "HELD")
            self.assertEqual(owner.active_count, 1)
            self.assertEqual(owner.retained_connection_count, 1)

            self.assertIs(
                resource._ManagedConnection__token,
                captured["token"],
            )

            self.assertIs(
                owner._DatabaseOwnership__connection_tokens[
                    id(resource)
                ],
                captured["token"],
            )

            self.assertIsNone(
                owner._DatabaseOwnership__acquisition_resource
            )

            self.assertFalse(
                owner._DatabaseOwnership__acquisition_step_busy
            )

            self.assertFalse(
                owner._DatabaseOwnership__cleanup_in_progress
            )

            raw = resource._ManagedConnection__connection

            cursor = raw.execute("SELECT 42")

            try:
                self.assertEqual(cursor.fetchone(), (42,))
            finally:
                cursor.close()

            resource.close()
            resource.close()

            self.assertEqual(resource.state, "CLOSED")

            with self.assertRaises(sqlite3.ProgrammingError):
                raw.execute("SELECT 42")

            self.assertEqual(owner.active_count, 0)
            self.assertEqual(owner.retained_connection_count, 0)

            owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")

        fd_after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(fd_before, fd_after)

        print(
            "\nAG VERIFICATION:",
            "FINAL" if target_final else "INITIAL",
            "FD:",
            fd_before,
            "->",
            fd_after,
        )

    def test_06_initial_verification_reentrancy(self):
        self._probe_verification_reentry(False)

    def test_07_final_verification_reentrancy(self):
        self._probe_verification_reentry(True)


    def _probe_issuance_exception(self, after_effect):
        import subprocess
        import sys

        fd_before = len(os.listdir("/proc/self/fd"))

        child = """
import os
import sys
from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_operation_lifecycle_v1 import OperationKind
from integrated_ownership_v1 import OwnershipInvalid

root = Path(sys.argv[1])
after_effect = sys.argv[2] == "after"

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

resource = ManagedConnection(
    owner,
    authority=authority,
)

original_begin = owner._owner.begin_operation

failure = RuntimeError("Injected token issuance failure")

observations = []
issued = []

def snapshot():
    return (
        owner.state,
        owner.active_count,
        owner.retained_connection_count,
        resource.state,
        resource._ManagedConnection__connection,
        resource._ManagedConnection__token,
        resource._ManagedConnection__retained,
        owner._DatabaseOwnership__acquisition_resource,
        owner._DatabaseOwnership__acquisition_phase,
        owner._DatabaseOwnership__acquisition_step_busy,
        owner._DatabaseOwnership__cleanup_in_progress,
        dict(owner._DatabaseOwnership__retained_connections),
        dict(owner._DatabaseOwnership__connection_tokens),
    )

def injected_begin(*args, **kwargs):
    assert owner.state == "HELD"
    assert resource.state == "OPENING"
    assert owner.active_count == 0
    assert owner.retained_connection_count == 1

    assert (
        owner._DatabaseOwnership__acquisition_phase
        == "INITIALIZING"
    )

    assert owner._DatabaseOwnership__acquisition_step_busy

    observations.append("before")

    if after_effect:
        token = original_begin(*args, **kwargs)

        issued.append(token)

        assert owner.active_count == 1

        observations.append("after")

    raise failure

with patch.object(
    owner._owner,
    "begin_operation",
    new=injected_begin,
), patch(
    "integrated_managed_connection_v1.sqlite3.connect"
) as connect:

    try:
        resource.open()
    except RuntimeError as exc:
        assert exc is failure
    else:
        raise AssertionError("Expected issuance exception")

    connect.assert_not_called()

assert observations == (
    ["before", "after"] if after_effect else ["before"]
)

assert len(issued) == int(after_effect)

assert owner.state == "CLEANUP_FAILED"
assert resource.state == "CLEANUP_FAILED"

assert owner.active_count == int(after_effect)
assert owner.retained_connection_count == 1

assert resource._ManagedConnection__retained
assert resource._ManagedConnection__connection is None
assert resource._ManagedConnection__token is None

assert (
    owner._DatabaseOwnership__retained_connections[
        id(resource)
    ] is resource
)

assert not owner._DatabaseOwnership__connection_tokens

assert owner._DatabaseOwnership__acquisition_resource is None
assert not owner._DatabaseOwnership__acquisition_step_busy
assert not owner._DatabaseOwnership__cleanup_in_progress

before = snapshot()

try:
    owner.begin_operation(
        OperationKind.WORKER,
        authority=authority,
    )
except OwnershipInvalid:
    pass
else:
    raise AssertionError("Worker admission unexpectedly allowed")

assert snapshot() == before

try:
    owner.close(authority=authority)
except Exception as exc:
    assert type(exc).__name__ == "OwnershipCleanupFailed"
else:
    raise AssertionError("Owner release unexpectedly allowed")

assert snapshot() == before

print("EXCEPTION IDENTITY: PASS", flush=True)
print("SQLITE CREATION: NOT REACHED", flush=True)
print("OWNER STATE:", owner.state, flush=True)
print("RESOURCE STATE:", resource.state, flush=True)
print("ACTIVE TOKENS:", owner.active_count, flush=True)
print("RETAINED RESOURCES:", owner.retained_connection_count, flush=True)
print("GUARD RESET: PASS", flush=True)
print("REJECTED ADMISSION ATOMICITY: PASS", flush=True)
print("REJECTED RELEASE ATOMICITY: PASS", flush=True)
print("CHILD FD: NOT CERTIFIED", flush=True)
print("FORCED RECOVERY: NOT PERFORMED", flush=True)

os._exit(0)
"""

        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    child,
                    directory,
                    "after" if after_effect else "before",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                env={
                    **os.environ,
                    "PYTHONOPTIMIZE": "0",
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
            )

            print(
                "\\nAG ISSUANCE EXCEPTION:",
                "AFTER EFFECT" if after_effect else "BEFORE EFFECT",
            )

            print(result.stdout)

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            self.assertIn(
                "FORCED RECOVERY: NOT PERFORMED",
                result.stdout,
            )

        fd_after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(fd_before, fd_after)

        print(
            "PARENT FD:",
            fd_before,
            "->",
            fd_after,
        )

    def test_08_issuance_before_effect_exception(self):
        self._probe_issuance_exception(False)

    def test_09_issuance_after_effect_exception(self):
        self._probe_issuance_exception(True)


    def _probe_failure_cleanup_boundary(self, stage):
        import subprocess
        import sys

        fd_before = len(os.listdir("/proc/self/fd"))

        child = """
import os
import sys
import sqlite3

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_operation_lifecycle_v1 import (
    LifecycleBusy,
    OperationKind,
)
from integrated_ownership_v1 import OwnershipInvalid

root = Path(sys.argv[1])
stage = sys.argv[2]

root.chmod(0o700)

fd_before = len(os.listdir("/proc/self/fd"))

authority = object()

owner = DatabaseOwnership(
    root / "managed.db",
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

captured = {}
observations = []

failure = RuntimeError("Injected acquisition failure")

original_begin = owner.begin_connection_operation
original_verify = owner.require_connection_operation
original_failure = resource._require_failure_retention
original_cleanup = resource._require_cleanup_admission
original_close = resource._close_resource

def snapshot():
    return (
        owner.state,
        owner.active_count,
        owner.retained_connection_count,
        resource.state,
        resource._ManagedConnection__connection,
        resource._ManagedConnection__token,
        resource._ManagedConnection__retained,
        owner._DatabaseOwnership__acquisition_resource,
        owner._DatabaseOwnership__acquisition_phase,
        owner._DatabaseOwnership__acquisition_step_busy,
        owner._DatabaseOwnership__cleanup_in_progress,
        dict(owner._DatabaseOwnership__retained_connections),
        dict(owner._DatabaseOwnership__connection_tokens),
    )

def begin(*args, **kwargs):
    token = original_begin(*args, **kwargs)

    captured["token"] = token
    captured["permit"] = kwargs["permit"]

    return token

def reject(label, operation, expected, exact_name=None):
    before = snapshot()

    try:
        operation()
    except expected as exc:
        if exact_name is not None:
            assert type(exc).__name__ == exact_name
    else:
        raise AssertionError("Unexpected admission: " + label)

    assert snapshot() == before

    observations.append(label)

def failure_operation():
    owner.mark_managed_resource_failure(
        resource,
        authority=authority,
        permit=captured["permit"],
    )

def cleanup_operation():
    with owner.connection_cleanup(
        resource=resource,
        authority=authority,
        permit=captured["permit"],
    ):
        raise AssertionError("Unexpected cleanup entry")

def foreign_cleanup():
    with owner.connection_cleanup(
        resource=resource,
        authority=authority,
    ):
        raise AssertionError("Unexpected cleanup entry")

def failure_validator(*args, **kwargs):
    assert resource.state == "CLEANUP_FAILED"
    assert owner.state == "HELD"

    assert owner._DatabaseOwnership__acquisition_step_busy

    assert (
        owner._DatabaseOwnership__acquisition_phase
        == "INITIALIZING"
    )

    reject(
        "failure_before",
        failure_operation,
        LifecycleBusy,
    )

    result = original_failure(*args, **kwargs)

    reject(
        "failure_after",
        failure_operation,
        LifecycleBusy,
    )

    return result

def cleanup_validator(*args, **kwargs):
    if stage == "validator":
        assert owner._DatabaseOwnership__acquisition_step_busy

        assert (
            owner._DatabaseOwnership__acquisition_phase
            == "INITIALIZING"
        )

        reject(
            "cleanup_before",
            cleanup_operation,
            LifecycleBusy,
        )

    result = original_cleanup(*args, **kwargs)

    if stage == "validator":
        reject(
            "cleanup_after",
            cleanup_operation,
            LifecycleBusy,
        )

    return result

def verify(*args, **kwargs):
    assert not kwargs.get("final", False)

    raw = resource._ManagedConnection__connection

    assert raw is not None

    captured["raw"] = raw

    raise failure

def close_callback(*args, **kwargs):
    if stage == "execution":
        assert resource.state == "CLOSING"

        assert (
            owner._DatabaseOwnership__acquisition_phase
            == "CLEANING"
        )

        assert owner._DatabaseOwnership__cleanup_in_progress
        assert not owner._DatabaseOwnership__acquisition_step_busy

        reject(
            "exact_permit_cleanup",
            cleanup_operation,
            OwnershipInvalid,
        )

        reject(
            "foreign_cleanup",
            foreign_cleanup,
            LifecycleBusy,
            "NestedConnectionCleanupBusy",
        )

        for kind in (
            OperationKind.WORKER,
            OperationKind.TRANSACTION,
            OperationKind.CONNECTION,
        ):
            reject(
                "admission_" + kind.name,
                lambda: owner.begin_operation(
                    kind,
                    authority=authority,
                ),
                LifecycleBusy,
            )

        reject(
            "owner_release",
            lambda: owner.close(authority=authority),
            LifecycleBusy,
        )

        raw = captured["raw"]

        cursor = raw.execute("SELECT 42")

        try:
            assert cursor.fetchone() == (42,)
        finally:
            cursor.close()

    result = original_close(*args, **kwargs)

    if stage == "execution":
        assert resource._ManagedConnection__connection is None

        assert owner.active_count == 1
        assert owner.retained_connection_count == 1

        try:
            captured["raw"].execute("SELECT 42")
        except sqlite3.ProgrammingError:
            pass
        else:
            raise AssertionError("Raw connection still open")

        observations.append("raw_closed_before_retirement")

    return result

def fail_connect(*args, **kwargs):
    raise failure

with patch.object(
    owner,
    "begin_connection_operation",
    new=begin,
):
    if stage == "failure":
        with patch.object(
            resource,
            "_require_failure_retention",
            new=failure_validator,
        ), patch(
            "integrated_managed_connection_v1.sqlite3.connect",
            new=fail_connect,
        ):
            try:
                resource.open()
            except RuntimeError as exc:
                assert exc is failure
            else:
                raise AssertionError("Expected acquisition failure")

    else:
        with patch.object(
            owner,
            "require_connection_operation",
            new=verify,
        ), patch.object(
            resource,
            "_require_cleanup_admission",
            new=cleanup_validator,
        ), patch.object(
            resource,
            "_close_resource",
            new=close_callback,
        ):
            try:
                resource.open()
            except RuntimeError as exc:
                assert exc is failure
            else:
                raise AssertionError("Expected verification failure")

assert owner._DatabaseOwnership__acquisition_resource is None
assert not owner._DatabaseOwnership__acquisition_step_busy
assert not owner._DatabaseOwnership__cleanup_in_progress

if stage == "failure":
    assert observations == [
        "failure_before",
        "failure_after",
    ]

    assert owner.state == "CLEANUP_FAILED"
    assert resource.state == "CLEANUP_FAILED"

    assert owner.active_count == 1
    assert owner.retained_connection_count == 1

    assert resource._ManagedConnection__retained

    assert (
        resource._ManagedConnection__token
        is captured["token"]
    )

    assert (
        owner._DatabaseOwnership__connection_tokens[
            id(resource)
        ] is captured["token"]
    )

    assert (
        owner._DatabaseOwnership__retained_connections[
            id(resource)
        ] is resource
    )

    for kind in (
        OperationKind.WORKER,
        OperationKind.TRANSACTION,
        OperationKind.CONNECTION,
    ):
        reject(
            "failed_admission_" + kind.name,
            lambda: owner.begin_operation(
                kind,
                authority=authority,
            ),
            OwnershipInvalid,
        )

    reject(
        "failed_owner_release",
        lambda: owner.close(authority=authority),
        Exception,
        "OwnershipCleanupFailed",
    )

    print("CHILD FD: NOT CERTIFIED", flush=True)
    print("FORCED RECOVERY: NOT PERFORMED", flush=True)

else:
    if stage == "validator":
        assert observations == [
            "cleanup_before",
            "cleanup_after",
        ]
    else:
        assert observations == [
            "exact_permit_cleanup",
            "foreign_cleanup",
            "admission_WORKER",
            "admission_TRANSACTION",
            "admission_CONNECTION",
            "owner_release",
            "raw_closed_before_retirement",
        ]

    assert owner.state == "HELD"
    assert resource.state == "CLOSED"

    assert owner.active_count == 0
    assert owner.retained_connection_count == 0

    try:
        captured["raw"].execute("SELECT 42")
    except sqlite3.ProgrammingError:
        pass
    else:
        raise AssertionError("Raw connection still open")

    resource.close()

    subsequent = ManagedConnection(
        owner,
        authority=authority,
    )

    subsequent.open()

    assert subsequent.state == "OPEN"

    subsequent.close()
    subsequent.close()

    assert owner.active_count == 0
    assert owner.retained_connection_count == 0

    owner.close(authority=authority)

    assert owner.state == "CLOSED"

    fd_after = len(os.listdir("/proc/self/fd"))

    assert fd_before == fd_after

    print(
        "CHILD FD:",
        fd_before,
        "->",
        fd_after,
        flush=True,
    )

print("OBSERVATIONS:", observations, flush=True)
print("EXCEPTION IDENTITY: PASS", flush=True)
print("GUARD RESET: PASS", flush=True)
print("OWNER STATE:", owner.state, flush=True)
print("RESOURCE STATE:", resource.state, flush=True)
print("ACTIVE TOKENS:", owner.active_count, flush=True)
print("RETAINED RESOURCES:", owner.retained_connection_count, flush=True)
print("BOUNDARY PROBE: PASS", flush=True)

os._exit(0)
"""

        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    "-u",
                    "-c",
                    child,
                    directory,
                    stage,
                ],
                capture_output=True,
                text=True,
                timeout=20,
                env={
                    **os.environ,
                    "PYTHONOPTIMIZE": "0",
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
            )

            print("AG BOUNDARY:", stage)
            print(result.stdout)

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            self.assertIn(
                "BOUNDARY PROBE: PASS",
                result.stdout,
            )

        fd_after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(fd_before, fd_after)

        print("PARENT FD:", fd_before, "->", fd_after)

    def test_10_failure_latch_reentrancy(self):
        self._probe_failure_cleanup_boundary("failure")

    def test_11_cleanup_validator_reentrancy(self):
        self._probe_failure_cleanup_boundary("validator")

    def test_12_cleanup_execution_boundary(self):
        self._probe_failure_cleanup_boundary("execution")

    def test_13_foreign_cleanup_state_preservation(self):
        fd_before = len(os.listdir("/proc/self/fd"))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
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

            healthy = ManagedConnection(
                owner,
                authority=authority,
            )

            primary = ManagedConnection(
                owner,
                authority=authority,
            )

            healthy.open()

            raw = healthy._ManagedConnection__connection
            token = healthy._ManagedConnection__token

            original = primary._require_retention_admission

            observations = []

            def snapshot():
                return (
                    owner.state,
                    owner.active_count,
                    owner.retained_connection_count,
                    healthy.state,
                    primary.state,
                    healthy._ManagedConnection__connection,
                    healthy._ManagedConnection__token,
                    healthy._ManagedConnection__retained,
                    owner._DatabaseOwnership__acquisition_resource,
                    owner._DatabaseOwnership__acquisition_phase,
                    owner._DatabaseOwnership__acquisition_step_busy,
                    owner._DatabaseOwnership__cleanup_in_progress,
                )

            def retention_callback(*args, **kwargs):
                before = snapshot()

                self.assertEqual(
                    owner._DatabaseOwnership__acquisition_phase,
                    "RETAINING",
                )

                self.assertTrue(
                    owner._DatabaseOwnership__acquisition_step_busy
                )

                with self.assertRaises(LifecycleBusy) as rejected:
                    healthy.close()

                self.assertEqual(
                    type(rejected.exception).__name__,
                    "NestedConnectionCleanupBusy",
                )

                self.assertEqual(snapshot(), before)

                self.assertEqual(healthy.state, "OPEN")

                self.assertIs(
                    healthy._ManagedConnection__connection,
                    raw,
                )

                self.assertIs(
                    healthy._ManagedConnection__token,
                    token,
                )

                self.assertTrue(
                    healthy._ManagedConnection__retained
                )

                cursor = raw.execute("SELECT 42")
                try:
                    self.assertEqual(cursor.fetchone(), (42,))
                finally:
                    cursor.close()

                observations.append("foreign_cleanup_rejected")

                return original(*args, **kwargs)

            with patch.object(
                primary,
                "_require_retention_admission",
                new=retention_callback,
            ):
                primary.open()

            self.assertEqual(
                observations,
                ["foreign_cleanup_rejected"],
            )

            self.assertEqual(owner.state, "HELD")
            self.assertEqual(healthy.state, "OPEN")
            self.assertEqual(primary.state, "OPEN")

            self.assertEqual(owner.active_count, 2)
            self.assertEqual(owner.retained_connection_count, 2)

            self.assertIsNone(
                owner._DatabaseOwnership__acquisition_resource
            )

            self.assertFalse(
                owner._DatabaseOwnership__acquisition_step_busy
            )

            self.assertFalse(
                owner._DatabaseOwnership__cleanup_in_progress
            )

            primary.close()
            primary.close()

            self.assertEqual(owner.active_count, 1)
            self.assertEqual(owner.retained_connection_count, 1)

            healthy.close()
            healthy.close()

            self.assertEqual(healthy.state, "CLOSED")
            self.assertEqual(primary.state, "CLOSED")

            with self.assertRaises(sqlite3.ProgrammingError):
                raw.execute("SELECT 42")

            self.assertEqual(owner.active_count, 0)
            self.assertEqual(owner.retained_connection_count, 0)

            owner.close(authority=authority)

            self.assertEqual(owner.state, "CLOSED")

        fd_after = len(os.listdir("/proc/self/fd"))

        self.assertEqual(fd_after, fd_before)

        print(
            "\nAG-T13 FD SNAPSHOT:",
            fd_before,
            "->",
            fd_after,
        )


if __name__ == "__main__":
    unittest.main()
