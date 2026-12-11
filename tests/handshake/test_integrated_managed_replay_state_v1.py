import tempfile
import unittest
from contextlib import closing

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_store_v1 import SCHEMA
from integrated_v1 import ContextIdentity, Role
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


class ReplayStateTests(unittest.TestCase):
    def test_managed_lookup(self):
        context = ContextIdentity(Role.INITIATOR, bytes(1984), b"p" * 1984, bytes(32))
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                owner, authority, writer, observer = opened_pair(directory)
                raw = observer._ManagedConnection__connection
                with closing(raw.execute("PRAGMA journal_mode=" + mode)) as cursor:
                    self.assertEqual(cursor.fetchone()[0].upper(), mode)
                raw.executescript(SCHEMA).close()
                txn = writer.begin_write()
                with self.assertRaises(ValueError):
                    txn.replay_state(context.replay_key)
                with self.assertRaises(OwnershipInvalid):
                    ManagedWriteTransaction(writer).replay_state(context)
                self.assertIsNone(txn.replay_state(context))
                txn.enroll_peer(context.peer_identity)
                txn.commit()
                raw.execute("INSERT INTO replay VALUES (?,?,?,?,?,1,'RESERVED')",
                            (context.replay_key, int(context.role), context.local_identity,
                             context.peer_identity, context.handshake_id)).close()
                for state in ("RESERVED", "RECOVERY", "CONSUMED", "ABORTED"):
                    raw.execute("UPDATE replay SET state=?", (state,)).close()
                    txn = writer.begin_write()
                    self.assertEqual(txn.replay_state(context), state)
                    txn.rollback()
                with self.assertRaises(OwnershipInvalid):
                    txn.replay_state(context)
                writer.close()
                observer.close()
                owner.close(authority=authority)

    def test_pending_count_counts_only_unfinished_records(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                owner, authority, writer, observer = opened_pair(directory)
                raw = observer._ManagedConnection__connection
                with closing(raw.execute("PRAGMA journal_mode=" + mode)) as cursor:
                    self.assertEqual(cursor.fetchone()[0].upper(), mode)
                raw.executescript(SCHEMA).close()
                txn = writer.begin_write()
                self.assertEqual(txn.pending_count(), 0)
                peer = b"p" * 1984
                txn.enroll_peer(peer)
                txn.commit()
                states = ("RESERVED", "RESERVED", "RECOVERY", "CONSUMED", "ABORTED")
                for n, state in enumerate(states):
                    context = ContextIdentity(Role.INITIATOR, bytes(1984), peer, bytes([n]) * 32)
                    raw.execute(
                        "INSERT INTO replay VALUES (?,?,?,?,?,1,?)",
                        (context.replay_key, int(context.role), context.local_identity,
                         peer, context.handshake_id, state),
                    ).close()
                txn = writer.begin_write()
                self.assertEqual(txn.pending_count(), 3)
                with self.assertRaises(OwnershipInvalid):
                    ManagedWriteTransaction(writer).pending_count()
                txn.rollback()
                with self.assertRaises(OwnershipInvalid):
                    txn.pending_count()
                writer.close()
                observer.close()
                owner.close(authority=authority)

    def test_missing_or_changed_schema_raises(self):
        context = ContextIdentity(Role.INITIATOR, bytes(1984), b"p" * 1984, bytes(32))
        variants = (
            ("", "EMPTY_SCHEMA"),
            (SCHEMA + "DROP TABLE replay;", "PARTIAL_SCHEMA"),
            (SCHEMA.replace("CHECK(length(replay_key)=32)", ""), "DEFINITION_MISMATCH"),
            (SCHEMA.replace("ON replay(peer,state)", "ON replay(state,peer)"), "DEFINITION_MISMATCH"),
            (SCHEMA + "CREATE VIEW sqliteXextra AS SELECT 1;", "UNEXPECTED_OBJECT"),
            (SCHEMA + 'CREATE INDEX "quoted index" ON trust(peer);', "UNEXPECTED_OBJECT"),
        )
        for ddl, category in variants:
            with self.subTest(category=category), tempfile.TemporaryDirectory() as directory:
                owner, authority, writer, observer = opened_pair(directory)
                observer._ManagedConnection__connection.executescript(ddl).close()
                txn = writer.begin_write()
                with self.assertRaises(SchemaVerificationError) as caught:
                    txn.replay_state(context)
                self.assertEqual(caught.exception.category, category)
                with self.assertRaises(SchemaVerificationError) as caught:
                    txn.pending_count()
                self.assertEqual(caught.exception.category, category)
                txn.rollback()
                writer.close()
                observer.close()
                owner.close(authority=authority)
