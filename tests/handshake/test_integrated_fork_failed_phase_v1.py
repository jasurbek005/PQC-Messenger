"""FAILED phase regression within Linux research scope."""

import os
import sys
import tempfile
import subprocess
import unittest

from pathlib import Path
from unittest.mock import patch

import integrated_managed_connection_v1 as managed

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_ownership_v1 import (
    OwnershipInvalid,
    OwnershipCleanupFailed,
)
from integrated_operation_lifecycle_v1 import OperationKind

from test_integrated_fork_cleanup_v1 import (
    private,
    fd_snapshot,
    registry_snapshot,
)


class FailedPhaseTests(unittest.TestCase):

    def test_01_failed_phase_lifecycle(self):

        before_fd = fd_snapshot()
        before_registry = registry_snapshot()

        with tempfile.TemporaryDirectory() as directory:

            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--failed-phase",
                    directory,
                ],
                cwd=Path(__file__).resolve().parent,
                capture_output=True,
                text=True,
                timeout=25,
            )

            print(result.stdout, end="", flush=True)

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            self.assertIn(
                "FAILED PHASE OBSERVED: PASS",
                result.stdout,
            )

            self.assertIn(
                "STICKY FAILURE PRESERVED: PASS",
                result.stdout,
            )

            self.assertIn(
                "FAILED PHASE FORK: PASS",
                result.stdout,
            )

            self.assertIn(
                "FAILED PHASE PARENT STATE: EXACT MATCH",
                result.stdout,
            )

            self.assertIn(
                "CHILD EXIT: 125",
                result.stdout,
            )

        self.assertEqual(fd_snapshot(), before_fd)
        self.assertEqual(registry_snapshot(), before_registry)

        print("SUPERVISOR FD: EXACT MATCH")
        print("SUPERVISOR REGISTRY: EXACT MATCH")


def run_failed_phase(directory):

    check = unittest.TestCase()

    root = Path(directory).resolve()
    root.chmod(0o700)

    authority = object()

    owner = DatabaseOwnership(
        root / "failed-phase.db",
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

    sentinel = RuntimeError(
        "Injected SQLite acquisition failure"
    )

    observations = []

    original = owner.mark_managed_resource_failure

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
            dict(private(owner, "connection_tokens")),
            dict(private(owner, "retained_connections")),
            fd_snapshot(),
            registry_snapshot(),
        )

    def observe_failure(*args, **kwargs):

        result = original(*args, **kwargs)

        check.assertEqual(
            private(owner, "acquisition_phase"),
            "FAILED",
        )

        check.assertIs(
            private(owner, "acquisition_resource"),
            resource,
        )

        check.assertIsNotNone(
            private(owner, "acquisition_permit")
        )

        check.assertFalse(
            private(owner, "acquisition_step_busy")
        )

        check.assertEqual(owner.state, "CLEANUP_FAILED")
        check.assertEqual(resource.state, "CLEANUP_FAILED")

        check.assertEqual(owner.active_count, 1)
        check.assertEqual(owner.retained_connection_count, 1)

        check.assertIsNone(
            private(resource, "connection")
        )

        check.assertTrue(
            private(resource, "retained")
        )

        from test_integrated_managed_fork_v1 import fork_child

        before_fork = snapshot()

        fork_child(
            lambda: os._exit(94),
            125,
        )

        check.assertEqual(snapshot(), before_fork)

        observations.append(snapshot())

        print("FAILED PHASE FORK: PASS", flush=True)
        print("FAILED PHASE PARENT STATE: EXACT MATCH", flush=True)
        print("FAILED PHASE OBSERVED: PASS", flush=True)

        return result

    def fail_connect(*args, **kwargs):
        raise sentinel

    with patch.object(
        owner,
        "mark_managed_resource_failure",
        new=observe_failure,
    ), patch.object(
        managed.sqlite3,
        "connect",
        new=fail_connect,
    ):

        with check.assertRaises(RuntimeError) as caught:
            resource.open()

    check.assertIs(caught.exception, sentinel)
    check.assertEqual(len(observations), 1)

    check.assertEqual(owner.state, "CLEANUP_FAILED")
    check.assertEqual(resource.state, "CLEANUP_FAILED")

    check.assertEqual(owner.active_count, 1)
    check.assertEqual(owner.retained_connection_count, 1)

    for name in (
        "acquisition_resource",
        "acquisition_phase",
        "acquisition_permit",
        "cleanup_resource",
    ):
        check.assertIsNone(private(owner, name))

    check.assertFalse(
        private(owner, "acquisition_step_busy")
    )

    check.assertFalse(
        private(owner, "cleanup_in_progress")
    )

    before = snapshot()

    for kind in OperationKind:

        with check.assertRaises(OwnershipInvalid):
            owner.begin_operation(
                kind,
                authority=authority,
            )

        check.assertEqual(snapshot(), before)

    with check.assertRaises(OwnershipCleanupFailed):
        owner.close(authority=authority)

    check.assertEqual(snapshot(), before)

    print("EXCEPTION IDENTITY: PASS")
    print("GUARD RESET: PASS")
    print("REJECTED ADMISSION ATOMICITY: PASS")
    print("REJECTED RELEASE ATOMICITY: PASS")
    print("STICKY FAILURE PRESERVED: PASS")
    print("FORCED RECOVERY: NOT PERFORMED")
    print("CHILD FD: NOT CERTIFIED")


if __name__ == "__main__":

    if len(sys.argv) == 3 and sys.argv[1] == "--failed-phase":
        run_failed_phase(sys.argv[2])
    else:
        unittest.main(verbosity=2)
