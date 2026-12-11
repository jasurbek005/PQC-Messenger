import tempfile
import unittest
from contextlib import closing, contextmanager

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_store_v1 import SCHEMA
from integrated_v1 import ContextIdentity, GLOBAL_LIMIT, Role
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


def context(peer, handshake):
    return ContextIdentity(Role.INITIATOR, bytes(1984), bytes([peer]) * 1984,
                           handshake.to_bytes(32, "big"))


@contextmanager
def pair(mode, schema=True):
    with tempfile.TemporaryDirectory() as directory:
        owner, authority, first, second = opened_pair(directory)
        db = second._ManagedConnection__connection
        with closing(db.execute("PRAGMA journal_mode=" + mode)) as cursor:
            assert cursor.fetchone()[0].upper() == mode
        if schema:
            db.executescript(SCHEMA).close()
        try:
            yield first, second
        finally:
            first.close()
            second.close()
            owner.close(authority=authority)


class ManagedReplayReservationTests(unittest.TestCase):
    def test_atomic_visibility_and_retry(self):
        ctx = context(1, 1)
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), pair(mode) as (writer, reader):
                txn = writer.begin_write()
                self.assertEqual(txn.reserve(ctx, 1), "UNTRUSTED")
                txn.enroll_peer(ctx.peer_identity)
                self.assertEqual(txn.reserve(ctx, 1), "RESERVED")
                self.assertEqual(txn.reserve(ctx, 2), "UNTRUSTED")
                self.assertEqual(txn.reserve(ctx, 1), "DUPLICATE")
                self.assertEqual(txn.pending_count(), 1)
                txn.rollback()
                next_txn = reader.begin_write()
                self.assertIsNone(next_txn.replay_state(ctx))
                next_txn.enroll_peer(ctx.peer_identity)
                self.assertEqual(next_txn.reserve(ctx, 1), "RESERVED")
                next_txn.commit()
                check = writer.begin_write()
                self.assertEqual(check.replay_state(ctx), "RESERVED")
                self.assertEqual(check.reserve(ctx, 1), "DUPLICATE")
                check.rollback()

    def test_limit_precedence(self):
        with pair("WAL") as (writer, _):
            txn = writer.begin_write()
            for peer in range(1, GLOBAL_LIMIT // 2 + 1):
                txn.enroll_peer(context(peer, 0).peer_identity)
                for handshake in (0, 1):
                    self.assertEqual(txn.reserve(context(peer, handshake), 1), "RESERVED")
                if peer == 1:
                    self.assertEqual(txn.reserve(context(peer, 2), 1), "PEER_LIMIT")
            self.assertEqual(txn.pending_count(), GLOBAL_LIMIT)
            self.assertEqual(txn.reserve(context(1, 0), 1), "DUPLICATE")
            self.assertEqual(txn.reserve(context(1, 2), 1), "GLOBAL_LIMIT")
            txn.rollback()

    def test_bad_inputs_binding_and_missing_schema(self):
        ctx = context(1, 0)
        with pair("DELETE", schema=False) as (writer, _):
            txn = writer.begin_write()
            statements = []
            writer._ManagedConnection__connection.set_trace_callback(statements.append)
            for value, rev in ((ctx.replay_key, 1), (ctx, True), (ctx, 0)):
                with self.assertRaises(ValueError):
                    txn.reserve(value, rev)
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(writer).reserve(ctx, 1)
            self.assertEqual(statements, [])
            with self.assertRaises(SchemaVerificationError):
                txn.reserve(ctx, 1)
            txn.rollback()
            with self.assertRaises(OwnershipInvalid):
                txn.reserve(ctx, 1)
