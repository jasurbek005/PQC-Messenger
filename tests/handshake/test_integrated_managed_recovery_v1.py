import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import ManagedConnection
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_v1 import MAX_REVISION, Role
from test_integrated_managed_install_v1 import prepare
from test_integrated_managed_intent_v1 import binding
from test_integrated_managed_schema_init_v1 import setup_pair
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


def crash(directory, mode, phase):
    owner, auth, writer, other = opened_pair(directory)
    other._ManagedConnection__connection.execute("PRAGMA journal_mode=" + mode).close()
    args = prepare(writer, auth, mode, Role.INITIATOR)
    writer.initialize_schema(authority=auth, journal_mode=mode, with_sessions=True)

    def stop(sql):
        if phase == "before" and sql.strip().upper().startswith("UPDATE MAIN.INTENT"):
            os._exit(71)

    writer._ManagedConnection__connection.set_trace_callback(stop)
    result = writer.install_session(**args)
    if result == "DURABLE" and phase == "after":
        os._exit(72)
    raise AssertionError("Missed crash point")


@contextmanager
def reopen(directory):
    auth = object()
    owner = DatabaseOwnership(Path(directory) / "db", authority=auth)
    owner.acquire(authority=auth)
    writer = ManagedConnection(owner, authority=auth)
    writer.open()
    try:
        yield writer, auth
    finally:
        writer.close()
        owner.close(authority=auth)


class ManagedRecoveryTests(unittest.TestCase):
    def test_crash_before_and_after_commit(self):
        for mode in ("DELETE", "WAL"):
            for phase in ("before", "after"):
                with self.subTest(mode=mode, phase=phase), tempfile.TemporaryDirectory() as tmp:
                    child = subprocess.run(
                        [sys.executable, "-B", __file__, tmp, mode, phase],
                        capture_output=True, timeout=20,
                    )
                    self.assertEqual(child.returncode, 71 if phase == "before" else 72, child.stderr)
                    item = binding()
                    with reopen(tmp) as (writer, auth):
                        opts = dict(authority=auth)
                        self.assertEqual(writer.finalize_abort(item, **opts), "BLOCKED")
                        if phase == "after":
                            self.assertEqual(writer.reconcile(item, **opts), "COMPLETE")
                            self.assertEqual(writer.fence_recovery(item, **opts), "ALREADY_COMMITTED")
                        else:
                            self.assertEqual(writer.reconcile(item, **opts), "WRITER_UNFENCED")
                            self.assertEqual(writer.fence_recovery(item, **opts), "FENCED")
                            self.assertEqual(writer.fence_recovery(item, **opts), "ALREADY_FENCED")
                            self.assertEqual(writer.install_session(item, 1, bytes(94), 1, 2, **opts),
                                             "STALE_FENCE")
                            self.assertEqual(writer.reconcile(item, **opts), "ABSENT")
                            self.assertEqual(writer.reconcile(item, reported_durable=True, **opts),
                                             "CONFLICT")
                            self.assertEqual(writer.finalize_abort(item, reported_durable=True, **opts),
                                             "BLOCKED")
                            self.assertEqual(writer.finalize_abort(item, **opts), "ABORTED")
                    with reopen(tmp) as (writer, auth):
                        self.assertEqual(writer.reconcile(item, authority=auth),
                                         "COMPLETE" if phase == "after" else "ABORTED")
                        if phase == "before":
                            self.assertEqual(writer.finalize_abort(item, authority=auth),
                                             "ALREADY_ABORTED")
                        txn = writer.begin_write()
                        self.assertEqual(txn.pending_count(), 0)
                        self.assertEqual(txn.reserve(item.context, 1), "DUPLICATE")
                        txn.rollback()

    def test_failure_on_second_update_restores_both_rows(self):
        with setup_pair("WAL") as (writer, db, auth):
            item = prepare(writer, auth, "WAL", Role.INITIATOR)["binding"]
            writer.initialize_schema(authority=auth, journal_mode="WAL", with_sessions=True)
            raw = writer._ManagedConnection__connection

            def deny(action, name, column, database, source):
                if action == sqlite3.SQLITE_UPDATE and name == "replay":
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            for operation, expected in ((writer.fence_recovery, "FENCED"),
                                        (writer.finalize_abort, "ABORTED")):
                sql = "SELECT intent.state,fence,replay.state FROM intent JOIN replay USING(replay_key)"
                before = db.execute(sql).fetchall()
                raw.set_authorizer(deny)
                try:
                    with self.assertRaises(sqlite3.DatabaseError):
                        operation(item, authority=auth)
                finally:
                    raw.set_authorizer(None)
                self.assertEqual(db.execute(sql).fetchall(), before)
                self.assertEqual(operation(item, authority=auth), expected)

    def test_responder_policy_corruption_and_partial_records(self):
        with setup_pair("DELETE") as (writer, db, auth):
            args = prepare(writer, auth, "DELETE", Role.RESPONDER)
            writer.initialize_schema(authority=auth, journal_mode="DELETE", with_sessions=True)
            item = args["binding"]
            self.assertEqual(writer.install_session(**args), "DURABLE")
            self.assertEqual(writer.reconcile(item, authority=auth, reported_durable=True), "COMPLETE")
            txn = writer.begin_write()
            txn.revoke_peer(item.context.peer_identity)
            txn.commit()
            self.assertEqual(writer.reconcile(item, authority=auth), "POLICY_BLOCKED")
            db.execute("UPDATE completion SET m3=zeroblob(76)").close()
            self.assertEqual(writer.reconcile(item, authority=auth), "CORRUPT")
            db.execute("DELETE FROM wrapped_keys").close()
            self.assertEqual(writer.reconcile(item, authority=auth), "PARTIAL")
            self.assertEqual(writer.finalize_abort(item, authority=auth), "BLOCKED")

    def test_binding_authority_schema_and_saturated_fence(self):
        with setup_pair("WAL") as (writer, db, auth):
            item = prepare(writer, auth, "WAL", Role.INITIATOR)["binding"]
            with self.assertRaises(OwnershipInvalid):
                writer.fence_recovery(item, authority=object())
            with self.assertRaises(ValueError):
                writer.reconcile(item, authority=auth, reported_durable=1)
            with self.assertRaises(SchemaVerificationError):
                writer.reconcile(item, authority=auth)
            writer.initialize_schema(authority=auth, journal_mode="WAL", with_sessions=True)
            wrong = replace(item, generation=2)
            self.assertEqual(writer.fence_recovery(wrong, authority=auth), "CONFLICT")
            self.assertEqual(writer.finalize_abort(wrong, authority=auth), "BLOCKED")
            db.execute("UPDATE intent SET fence=?", (MAX_REVISION,)).close()
            self.assertEqual(writer.fence_recovery(item, authority=auth), "FENCED")
            self.assertEqual(writer.install_session(item, MAX_REVISION, bytes(94), 1, 2,
                                                    authority=auth), "INVALID_RESERVATION")


if __name__ == "__main__":
    crash(*sys.argv[1:])
