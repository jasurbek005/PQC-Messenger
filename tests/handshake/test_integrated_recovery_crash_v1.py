"""Recovery transaction process-crash regression.

Host SQLite research only.
No physical power-loss or production durability claim.
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_v1 import Role
from integrated_recovery_v1 import RecoveryStore

from test_integrated_installation_crash_v1 import (
    make_fixture,
    make_binding,
    install,
)


OPERATIONS = ("FENCE", "ABORT")

CHECKPOINTS = (
    "UPDATE_1",
    "UPDATE_2",
    "AFTER_COMMIT",
)

TABLES = (
    "trust",
    "replay",
    "intent",
    "session",
    "wrapped_keys",
    "outgoing",
    "incoming",
    "completion",
)

INSTALLATION_TABLES = TABLES[3:]


class CrashConnection:
    """Delegate SQL execution to the real connection."""

    def __init__(self, db, operation, target):
        self.db = db
        self.operation = operation
        self.target = target
        self.updates = 0

    def __getattr__(self, name):
        return getattr(self.db, name)

    def hit(self, checkpoint):
        if checkpoint == self.target:
            print(
                f"CRASH_REACHED:{self.operation}:{checkpoint}",
                flush=True,
            )
            os.kill(os.getpid(), signal.SIGKILL)

    def execute(self, sql, *args, **kwargs):
        normalized = " ".join(sql.upper().split())

        cursor = self.db.execute(
            sql, *args, **kwargs
        )

        if normalized.startswith("UPDATE "):
            self.updates += 1

            expected = (
                "UPDATE INTENT",
                "UPDATE REPLAY",
            )

            if self.updates not in (1, 2):
                raise RuntimeError("Unexpected UPDATE count")

            if not normalized.startswith(
                expected[self.updates - 1] + " "
            ):
                raise RuntimeError("Unexpected UPDATE order")

            if self.operation == "FENCE":
                expected_set = (
                    "SET FENCE=",
                    "SET STATE='RECOVERY'",
                )
            else:
                expected_set = (
                    "SET STATE='ABORTED'",
                    "SET STATE='ABORTED'",
                )

            if expected_set[self.updates - 1] not in normalized:
                raise RuntimeError("Unexpected UPDATE target")

            if cursor.rowcount != 1:
                raise RuntimeError("UPDATE CAS mismatch")

            if not self.db.in_transaction:
                raise RuntimeError("UPDATE outside transaction")

            self.hit(f"UPDATE_{self.updates}")

        elif normalized == "COMMIT":
            if self.updates != 2:
                raise RuntimeError("Incomplete recovery writes")

            if self.db.in_transaction:
                raise RuntimeError("COMMIT did not finish")

            self.hit("AFTER_COMMIT")

        return cursor


def child(path, mode, role_name, operation, target, fixture_path):
    if operation not in OPERATIONS:
        raise ValueError("Invalid operation")

    if target not in CHECKPOINTS:
        raise ValueError("Invalid checkpoint")

    fixture = json.loads(
        Path(fixture_path).read_text()
    )

    binding = make_binding(fixture)

    if binding.context.role is not Role[role_name]:
        raise RuntimeError("Child role mismatch")

    store = RecoveryStore(path, mode)

    expected_state = (
        "WRITER_UNFENCED"
        if operation == "FENCE"
        else "ABSENT"
    )

    if store.reconcile(binding) != expected_state:
        raise RuntimeError("Child precondition mismatch")

    original_connect = store.connect

    def instrumented_connect():
        return CrashConnection(
            original_connect(),
            operation,
            target,
        )

    # Instrument only the child instance.
    # Keep the original writer and recovery methods.
    with patch.object(
        store,
        "connect",
        side_effect=instrumented_connect,
    ):
        if operation == "FENCE":
            result = store.fence_recovery(binding)
        else:
            result = store.finalize_abort(binding)

    raise RuntimeError(
        f"Crash checkpoint not reached: {result}"
    )


class RecoveryCrashRegression(unittest.TestCase):

    def snapshot(self, store):
        db = store.connect()

        try:
            db.execute("BEGIN")

            result = {
                table: db.execute(
                    f"SELECT * FROM {table} ORDER BY 1"
                ).fetchall()
                for table in TABLES
            }

            db.execute("COMMIT")
            return result

        finally:
            db.close()

    def assert_state(
        self,
        store,
        binding,
        mode,
        fence,
        intent_state,
        replay_state,
    ):
        self.assertTrue(store.integrity())

        self.assertEqual(
            store.read_intent(binding),
            (
                binding.installation_id,
                binding.sid,
                binding.th5,
                binding.generation,
                binding.revision,
                fence,
                intent_state,
            ),
        )

        self.assertEqual(
            store.replay_state(binding.context),
            replay_state,
        )

        self.assertEqual(
            store.pending_count(),
            0 if replay_state == "ABORTED" else 1,
        )

        expected = {
            "RESERVED": "WRITER_UNFENCED",
            "RECOVERY": "ABSENT",
            "ABORTED": "ABORTED",
        }

        self.assertEqual(
            store.reconcile(binding),
            expected[replay_state],
        )

        self.assertEqual(
            store.reconcile(
                binding,
                reported_durable=True,
            ),
            "CONFLICT",
        )

        db = store.connect()

        try:
            self.assertEqual(
                db.execute(
                    "PRAGMA journal_mode"
                ).fetchone()[0].upper(),
                mode,
            )

            self.assertEqual(
                db.execute(
                    "PRAGMA synchronous"
                ).fetchone()[0],
                2,
            )

            self.assertEqual(
                db.execute(
                    "PRAGMA foreign_keys"
                ).fetchone()[0],
                1,
            )

        finally:
            db.close()

        snapshot = self.snapshot(store)

        for table in INSTALLATION_TABLES:
            self.assertEqual(
                snapshot[table], [], msg=table
            )

        return snapshot

    def check_crash(self, mode, role, operation, target):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "recovery.db")

            fixture = make_fixture(role)
            binding = make_binding(fixture)
            context = binding.context

            fixture_path = Path(tmp) / "fixture.json"
            fixture_path.write_text(json.dumps(fixture))

            store = RecoveryStore(path, mode)

            self.assertIs(
                store.enroll(context.peer_identity),
                True,
            )

            self.assertEqual(
                store.reserve(context, 1),
                "RESERVED",
            )

            self.assertEqual(
                store.prepare_intent(binding),
                "PREPARED",
            )

            self.assertEqual(
                store.acquire_fence(binding),
                1,
            )

            if operation == "ABORT":
                self.assertEqual(
                    store.fence_recovery(binding),
                    "FENCED",
                )

                initial = (2, "PENDING", "RECOVERY")
                committed = (2, "ABORTED", "ABORTED")

            else:
                initial = (1, "PENDING", "RESERVED")
                committed = (2, "PENDING", "RECOVERY")

            before = self.assert_state(
                store, binding, mode, *initial
            )

            process = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--crash-child",
                    path,
                    mode,
                    role.name,
                    operation,
                    target,
                    str(fixture_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )

            self.assertEqual(
                process.returncode,
                -signal.SIGKILL,
                msg=process.stdout + "\n" + process.stderr,
            )

            self.assertEqual(
                process.stdout.splitlines(),
                [f"CRASH_REACHED:{operation}:{target}"],
            )

            self.assertEqual(process.stderr, "")

            reopened = RecoveryStore(path, mode)

            after_commit = target == "AFTER_COMMIT"

            expected = (
                committed if after_commit else initial
            )

            after = self.assert_state(
                reopened, binding, mode, *expected
            )

            if not after_commit:
                # Both UPDATEs must roll back atomically.
                self.assertEqual(after, before)

            else:
                # Only the intended recovery fields may change.
                expected_rows = dict(before)

                intent = list(before["intent"][0])
                replay = list(before["replay"][0])

                intent[-2] = expected[0]
                intent[-1] = expected[1]
                replay[-1] = expected[2]

                expected_rows["intent"] = [tuple(intent)]
                expected_rows["replay"] = [tuple(replay)]

                self.assertEqual(after, expected_rows)

            self.assertEqual(
                reopened.reserve(context, 1),
                "DUPLICATE",
            )

            self.assertIsNone(
                reopened.acquire_fence(binding)
            )

            if expected[2] == "RESERVED":
                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "BLOCKED",
                )

                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "FENCED",
                )

            elif expected[2] == "RECOVERY":
                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "ALREADY_FENCED",
                )

            else:
                self.assertEqual(
                    reopened.fence_recovery(binding),
                    "ALREADY_ABORTED",
                )

            if expected[2] != "ABORTED":
                self.assert_state(
                    reopened,
                    binding,
                    mode,
                    2,
                    "PENDING",
                    "RECOVERY",
                )

                self.assertEqual(
                    install(reopened, binding, fixture),
                    "STALE_FENCE",
                )

                self.assertEqual(
                    reopened.finalize_abort(
                        binding,
                        reported_durable=True,
                    ),
                    "BLOCKED",
                )

                self.assertEqual(
                    reopened.finalize_abort(binding),
                    "ABORTED",
                )

            self.assertEqual(
                reopened.finalize_abort(binding),
                "ALREADY_ABORTED",
            )

            self.assertEqual(
                reopened.fence_recovery(binding),
                "ALREADY_ABORTED",
            )

            self.assertEqual(
                install(reopened, binding, fixture),
                "INVALID_INTENT_STATE",
            )

            final_rows = self.assert_state(
                reopened,
                binding,
                mode,
                2,
                "ABORTED",
                "ABORTED",
            )

            expected_final = dict(before)

            intent = list(before["intent"][0])
            replay = list(before["replay"][0])

            intent[-2:] = [2, "ABORTED"]
            replay[-1] = "ABORTED"

            expected_final["intent"] = [tuple(intent)]
            expected_final["replay"] = [tuple(replay)]

            self.assertEqual(final_rows, expected_final)

            final = RecoveryStore(path, mode)

            self.assertEqual(
                self.assert_state(
                    final,
                    binding,
                    mode,
                    2,
                    "ABORTED",
                    "ABORTED",
                ),
                final_rows,
            )

            self.assertEqual(
                final.reserve(context, 1),
                "DUPLICATE",
            )

            self.assertIsNone(
                final.acquire_fence(binding)
            )

            self.assertEqual(
                self.snapshot(final),
                final_rows,
            )

            print(
                f"RECOVERY CRASH PASS: {mode} "
                f"{role.name} {operation} {target}",
                flush=True,
            )


def make_test(mode, role, operation, target):
    def test(self):
        self.check_crash(
            mode, role, operation, target
        )

    return test


for mode in ("DELETE", "WAL"):
    for role in (Role.INITIATOR, Role.RESPONDER):
        for operation in OPERATIONS:
            for target in CHECKPOINTS:
                name = (
                    f"test_{mode.lower()}_"
                    f"{role.name.lower()}_"
                    f"{operation.lower()}_"
                    f"{target.lower()}"
                )

                setattr(
                    RecoveryCrashRegression,
                    name,
                    make_test(
                        mode, role, operation, target
                    ),
                )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--crash-child"]:
        child(*sys.argv[2:])
    else:
        unittest.main(verbosity=2)
