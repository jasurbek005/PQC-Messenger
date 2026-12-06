"""Managed cleanup isolation regression fixtures.

Linux host research model only.

Irreversible cleanup failures are isolated in child
processes. No automatic ownership recovery is authorized.
"""

import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_database_ownership_v1 import DatabaseOwnership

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
    LifecycleBusy,
    OperationKind,
)


class ConnectionProbe:

    def __init__(self, raw, scenario, events):
        self.raw = raw
        self.scenario = scenario
        self.events = events

    def execute(self, *args, **kwargs):
        return self.raw.execute(*args, **kwargs)

    def close(self):
        self.events.append("close_attempt")

        if self.scenario == "close_failure":
            raise OSError("Injected close failure")

        self.raw.close()
        self.events.append("close_completed")


def reject(expected, operation):
    try:
        operation()
    except expected:
        return
    raise AssertionError(
        f"Expected rejection: {expected.__name__}"
    )


def failure_probe(scenario, root):

    authority = object()

    owner = DatabaseOwnership(
        root / "managed.db",
        authority=authority,
    )

    owner.acquire(
        create=True,
        authority=authority,
    )

    existing = ManagedConnection(
        owner,
        authority=authority,
    )

    existing.open()

    connection = ManagedConnection(
        owner,
        authority=authority,
    )

    events = []
    original_connect = sqlite3.connect

    def connect(*args, **kwargs):
        return ConnectionProbe(
            original_connect(*args, **kwargs),
            scenario,
            events,
        )

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect",
        side_effect=connect,
    ):
        connection.open()

    assert owner.active_count == 2

    original_finish = owner.finish_connection_operation

    def finish(*args, **kwargs):

        events.append("retirement_attempt")

        if scenario == "retirement_failure":
            raise RuntimeError(
                "Injected before-effect failure"
            )

        result = original_finish(*args, **kwargs)

        events.append("retirement_completed")

        if scenario == "retirement_after_effect":
            raise RuntimeError(
                "Injected after-effect failure"
            )

        return result

    with patch.object(
        owner,
        "finish_connection_operation",
        side_effect=finish,
    ):
        reject(
            ManagedConnectionCleanupFailed,
            connection.close,
        )

    assert connection.state == "CLEANUP_FAILED"
    assert owner.state == "CLEANUP_FAILED"

    expected = (
        1 if scenario == "retirement_after_effect"
        else 2
    )

    assert owner.active_count == expected

    before_retry = list(events)

    reject(
        ManagedConnectionCleanupFailed,
        connection.close,
    )

    assert events == before_retry

    reject(
        OwnershipInvalid,
        existing.require_open,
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
            lambda: owner.begin_operation(
                kind,
                authority=authority,
            ),
        )

    new_connection = ManagedConnection(
        owner,
        authority=authority,
    )

    with patch(
        "integrated_managed_connection_v1.sqlite3.connect"
    ) as forbidden_connect:

        reject(
            OwnershipInvalid,
            new_connection.open,
        )

        forbidden_connect.assert_not_called()

    reject(
        OwnershipCleanupFailed,
        lambda: owner.close(
            authority=authority,
        ),
    )

    contender = DatabaseOwnership(
        owner.database_path,
    )

    reject(
        OwnershipBusy,
        contender.acquire,
    )

    existing.close()

    assert existing.state == "CLOSED"
    assert owner.state == "CLEANUP_FAILED"
    assert owner.active_count == expected - 1

    reject(
        OwnershipCleanupFailed,
        lambda: owner.close(
            authority=authority,
        ),
    )

    if scenario == "retirement_after_effect":
        assert owner.active_count == 0


def atomicity_probe(scenario, root):

    authority = object()

    owner = DatabaseOwnership(
        root / "atomicity.db",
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

    connection.open()

    original_finish = owner.finish_connection_operation

    entered = threading.Event()
    attempted = threading.Event()
    completed = threading.Event()

    results = []

    def contender():

        try:
            assert entered.wait(5)

            attempted.set()

            if scenario == "concurrent_release":
                owner.close(
                    authority=authority,
                )

            elif scenario == "concurrent_admission":
                owner.begin_operation(
                    OperationKind.CONNECTION,
                    authority=authority,
                )

            else:
                raise AssertionError(
                    "Invalid concurrent scenario"
                )

        except BaseException as exc:
            results.append(exc)

        else:
            results.append("UNEXPECTED_ACCEPTANCE")

        finally:
            completed.set()

    def finish(*args, **kwargs):

        original_finish(*args, **kwargs)

        assert owner.active_count == 0

        if scenario == "reentrant_release":

            reject(
                LifecycleBusy,
                lambda: owner.close(
                    authority=authority,
                ),
            )

        elif scenario == "reentrant_admission":

            for kind in OperationKind:

                reject(
                    LifecycleBusy,
                    lambda: owner.begin_operation(
                        kind,
                        authority=authority,
                    ),
                )

        else:
            entered.set()

            assert attempted.wait(5)
            assert not completed.wait(0.15)

        raise RuntimeError(
            "Injected retirement after-effect failure"
        )

    worker = None

    if scenario.startswith("concurrent_"):

        worker = threading.Thread(
            target=contender,
            daemon=True,
        )

        worker.start()

    with patch.object(
        owner,
        "finish_connection_operation",
        side_effect=finish,
    ):
        reject(
            ManagedConnectionCleanupFailed,
            connection.close,
        )

    assert owner.state == "CLEANUP_FAILED"
    assert connection.state == "CLEANUP_FAILED"
    assert owner.active_count == 0

    if worker is not None:

        worker.join(timeout=5)

        assert not worker.is_alive()
        assert completed.is_set()
        assert len(results) == 1

        expected = (
            OwnershipCleanupFailed
            if scenario == "concurrent_release"
            else OwnershipInvalid
        )

        assert isinstance(results[0], expected), results

    reject(
        OwnershipCleanupFailed,
        lambda: owner.close(
            authority=authority,
        ),
    )


class CleanupIsolationTests(unittest.TestCase):

    def run_probe(self, scenario):

        with tempfile.TemporaryDirectory() as temp:

            root = Path(temp).resolve()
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

    def test_01_close_failure(self):
        self.run_probe("close_failure")

    def test_02_retirement_failure(self):
        self.run_probe("retirement_failure")

    def test_03_retirement_after_effect(self):
        self.run_probe("retirement_after_effect")

    def test_04_reentrant_release(self):
        self.run_probe("reentrant_release")

    def test_05_reentrant_admission(self):
        self.run_probe("reentrant_admission")

    def test_06_concurrent_release(self):
        self.run_probe("concurrent_release")

    def test_07_concurrent_admission(self):
        self.run_probe("concurrent_admission")

    def make_owner(self, managed=True):

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        root = Path(temp.name).resolve()
        root.chmod(0o700)

        authority = object() if managed else None

        owner = DatabaseOwnership(
            root / "authority.db",
            authority=authority,
        )

        self.addCleanup(
            owner.close,
            authority=authority,
        )

        owner.acquire(
            create=True,
            authority=authority,
        )

        return owner, authority

    def assert_cleanup_rejected(
        self,
        owner,
        authority,
    ):
        with self.assertRaises(OwnershipInvalid):

            with owner.connection_cleanup(
                authority=authority,
            ):
                self.fail(
                    "Unauthorized cleanup entered"
                )

        self.assertEqual(owner.state, "HELD")
        self.assertEqual(owner.active_count, 0)

    def test_08_missing_cleanup_authority(self):

        owner, authority = self.make_owner()

        self.assert_cleanup_rejected(owner, None)

        owner.require_held(
            authority=authority,
        )

    def test_09_wrong_cleanup_authority(self):

        owner, authority = self.make_owner()

        self.assert_cleanup_rejected(
            owner,
            object(),
        )

        owner.require_held(
            authority=authority,
        )

    def test_10_standalone_cleanup_rejected(self):

        owner, authority = self.make_owner(
            managed=False,
        )

        self.assert_cleanup_rejected(owner, None)

        owner.require_held(
            authority=authority,
        )


if __name__ == "__main__":

    if len(sys.argv) == 4 and sys.argv[1] == "--probe":

        scenario = sys.argv[2]
        root = Path(sys.argv[3]).resolve()

        if scenario in (
            "close_failure",
            "retirement_failure",
            "retirement_after_effect",
        ):
            failure_probe(scenario, root)

        elif scenario in (
            "reentrant_release",
            "reentrant_admission",
            "concurrent_release",
            "concurrent_admission",
        ):
            atomicity_probe(scenario, root)

        else:
            raise ValueError("Unknown probe scenario")

        print(
            f"SCENARIO PASS: {scenario}",
            flush=True,
        )

        sys.stdout.flush()
        sys.stderr.flush()

        # Deliberate termination of isolated fault
        # fixtures. Never retry uncertain cleanup.
        os._exit(0)

    unittest.main(verbosity=2)
