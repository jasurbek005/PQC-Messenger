import unittest

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_v1 import ContextIdentity, Role
from test_integrated_managed_replay_reservation_v1 import context, pair


class ManagedReplayAbortTests(unittest.TestCase):
    def test_rollback_commit_and_duplicate(self):
        for mode in ("DELETE", "WAL"):
            for role in Role:
                with self.subTest(mode=mode, role=role), pair(mode) as (first, second):
                    ctx = ContextIdentity(role, bytes(1984), b"a" * 1984, bytes(32))
                    txn = first.begin_write()
                    self.assertEqual(txn.abort_reservation(ctx, 1), "NOT_FOUND")
                    txn.enroll_peer(ctx.peer_identity)
                    self.assertEqual(txn.reserve(ctx, 1), "RESERVED")
                    txn.commit()
                    txn = second.begin_write()
                    self.assertEqual(txn.abort_reservation(ctx, 2), "CONFLICT")
                    self.assertEqual(txn.pending_count(), 1)
                    self.assertEqual(txn.abort_reservation(ctx, 1), "ABORTED")
                    self.assertEqual(txn.pending_count(), 0)
                    txn.rollback()
                    txn = first.begin_write()
                    self.assertEqual(txn.replay_state(ctx), "RESERVED")
                    self.assertEqual(txn.abort_reservation(ctx, 1), "ABORTED")
                    txn.commit()
                    check = second.begin_write()
                    self.assertEqual(check.abort_reservation(ctx, 1), "ALREADY_ABORTED")
                    self.assertEqual(check.reserve(ctx, 1), "DUPLICATE")
                    self.assertEqual(check.pending_count(), 0)
                    check.rollback()

    def test_protected_states_and_mismatched_identity(self):
        ctx = context(1, 1)
        with pair("WAL") as (writer, _):
            txn = writer.begin_write()
            txn.enroll_peer(ctx.peer_identity)
            txn.reserve(ctx, 1)
            db = writer._ManagedConnection__connection
            for state in ("RECOVERY", "CONSUMED"):
                db.execute("UPDATE replay SET state=?", (state,)).close()
                self.assertEqual(txn.abort_reservation(ctx, 1), "BLOCKED")
                self.assertEqual(txn.replay_state(ctx), state)
            db.execute("UPDATE replay SET state='RESERVED', role=2").close()
            self.assertEqual(txn.abort_reservation(ctx, 1), "CONFLICT")
            self.assertEqual(txn.replay_state(ctx), "RESERVED")
            txn.rollback()

    def test_authority_inputs_and_coordinator_schema(self):
        ctx = context(1, 1)
        with pair("DELETE") as (writer, _):
            txn = writer.begin_write()
            db = writer._ManagedConnection__connection
            statements = []
            db.set_trace_callback(statements.append)
            for value, rev in ((ctx.replay_key, 1), (ctx, True), (ctx, 0)):
                with self.assertRaises(ValueError):
                    txn.abort_reservation(value, rev)
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(writer).abort_reservation(ctx, 1)
            self.assertEqual(statements, [])
            txn.enroll_peer(ctx.peer_identity)
            txn.reserve(ctx, 1)
            db.execute("CREATE TABLE intent(replay_key BLOB)").close()
            with self.assertRaises(SchemaVerificationError):
                txn.abort_reservation(ctx, 1)
            db.execute("DROP TABLE intent").close()
            self.assertEqual(txn.replay_state(ctx), "RESERVED")
            txn.rollback()
            with self.assertRaises(OwnershipInvalid):
                txn.abort_reservation(ctx, 1)
