import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from integrated_managed_connection_v1 import ManagedConnection
from integrated_operation_lifecycle_v1 import LifecycleBusy, OperationKind
from integrated_ownership_v1 import OwnershipInvalid
from test_integrated_managed_intent_v1 import binding
from test_integrated_managed_recovery_v1 import reopen
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


def seed(directory, mode):
    owner, auth, first, second = opened_pair(directory)
    second._ManagedConnection__connection.execute("PRAGMA journal_mode=" + mode).close()
    first.initialize_schema(authority=auth, journal_mode=mode, with_sessions=True)
    txn = first.begin_write()
    txn.enroll_peer(binding().context.peer_identity)
    for item in (binding(), binding(2)):
        assert txn.reserve(item.context, 1) == "RESERVED"
    assert txn.prepare_intent(binding()) == "PREPARED"
    assert txn.acquire_fence(binding()) == 1
    txn.commit()
    first.close()
    second.close()
    owner.close(authority=auth)


LOCAL = binding().context.local_identity
A, B = binding().replay_key, binding(2).replay_key


class RestartTests(unittest.TestCase):
    def test_new_process_before_and_after_commit(self):
        child = Path(__file__).with_name("test_integrated_managed_recovery_v1.py")
        for mode in ("DELETE", "WAL"):
            for phase in ("before", "after"):
                with self.subTest(mode=mode, phase=phase), tempfile.TemporaryDirectory() as tmp:
                    result = subprocess.run([sys.executable, "-B", str(child), tmp, mode, phase],
                                            capture_output=True, timeout=20)
                    self.assertEqual(result.returncode, 71 if phase == "before" else 72, result.stderr)
                    with reopen(tmp) as (writer, auth):
                        def run(**opts):
                            return writer.restart_recovery(LOCAL, authority=auth, **opts)
                        expected = "WRITER_UNFENCED" if phase == "before" else "COMPLETE"
                        self.assertEqual(run(inspect_keys=(A,)), {A: expected})
                        resolved = "ABORTED" if phase == "before" else "COMPLETE"
                        self.assertEqual(run(abort_keys=(A,)), {A: resolved})
                    with reopen(tmp) as (writer, auth):
                        self.assertEqual(writer.restart_recovery(LOCAL, authority=auth,
                                                                 abort_keys=(A,)), {A: resolved})
                        txn = writer.begin_write()
                        self.assertEqual(txn.reserve(binding().context, 1), "DUPLICATE")
                        txn.rollback()

    def test_scoped_inspection_and_targeted_pre_intent_abort(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, "WAL")
            with reopen(tmp) as (writer, auth):
                def run(**opts):
                    return writer.restart_recovery(LOCAL, authority=auth, **opts)
                expected = {A: "WRITER_UNFENCED", B: "PRE_INTENT"}
                self.assertEqual(run(), expected)
                self.assertEqual(writer.restart_recovery(b"x"*1984, authority=auth,
                                                         abort_keys=(A, B)),
                                 {A: "NOT_FOUND", B: "NOT_FOUND"})
                self.assertEqual(run(), expected)
                self.assertEqual(run(abort_keys=(B,)), {A: "WRITER_UNFENCED", B: "ABORTED"})
                self.assertEqual(run(), {A: "WRITER_UNFENCED"})
                self.assertEqual(run(abort_keys=(A,)), {A: "ABORTED"})
                self.assertEqual(run(), {})

    def test_reported_durability_cannot_be_withdrawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, "DELETE")
            with reopen(tmp) as (writer, auth):
                def run(**opts):
                    return writer.restart_recovery(LOCAL, authority=auth, **opts)
                with self.assertRaises(ValueError):
                    run(reported_durable=(A,), abort_keys=(A,))
                self.assertEqual(run(reported_durable=(A, B)), {A: "CONFLICT", B: "CONFLICT"})
                with self.assertRaises(ValueError):
                    run(abort_keys=(A,))
                self.assertEqual(run(), {A: "CONFLICT", B: "CONFLICT"})

    def test_authority_and_admission_close_startup_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, "DELETE")
            for kind in ("transaction", "worker", "connection"):
                with self.subTest(kind=kind), reopen(tmp) as (writer, auth):
                    with self.assertRaises(OwnershipInvalid):
                        writer.restart_recovery(LOCAL, authority=object())
                    owner = writer._ManagedConnection__owner
                    if kind == "transaction":
                        writer.begin_write().rollback()
                    elif kind == "worker":
                        token = owner.begin_operation(OperationKind.WORKER, authority=auth)
                        owner.finish_operation(token, authority=auth)
                    else:
                        other = ManagedConnection(owner, authority=auth)
                        other.open()
                        other.close()
                    with self.assertRaises(LifecycleBusy):
                        writer.restart_recovery(LOCAL, authority=auth, abort_keys=(A, B))
                    self.assertEqual(owner.active_count, 1)

    def test_failure_rolls_back_fence_and_all_selected_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, "WAL")
            with reopen(tmp) as (writer, auth):
                raw = writer._ManagedConnection__connection

                def deny(action, name, column, database, source):
                    if action == sqlite3.SQLITE_UPDATE and name == "replay":
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK

                raw.set_authorizer(deny)
                try:
                    with self.assertRaises(sqlite3.DatabaseError):
                        writer.restart_recovery(LOCAL, authority=auth, abort_keys=(A, B))
                finally:
                    raw.set_authorizer(None)
                self.assertFalse(raw.in_transaction)
                self.assertEqual(raw.execute("SELECT fence FROM intent").fetchone(), (1,))
                self.assertEqual(writer.restart_recovery(LOCAL, authority=auth),
                                 {A: "WRITER_UNFENCED", B: "PRE_INTENT"})

    def test_mismatched_replay_key_cannot_be_aborted(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed(tmp, "DELETE")
            with reopen(tmp) as (writer, auth):
                raw = writer._ManagedConnection__connection
                raw.execute("UPDATE replay SET role=2 WHERE replay_key=?", (B,)).close()
                result = writer.restart_recovery(LOCAL, authority=auth, abort_keys=(B,))
                self.assertEqual(result[B], "CONFLICT")
                self.assertEqual(raw.execute("SELECT state FROM replay WHERE replay_key=?",
                                             (B,)).fetchone(), ("RESERVED",))
