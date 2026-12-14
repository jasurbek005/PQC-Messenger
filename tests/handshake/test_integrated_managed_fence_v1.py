import sqlite3
import tempfile
import unittest
from dataclasses import replace

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_v1 import Role
from test_integrated_managed_intent_v1 import binding
from test_integrated_managed_schema_init_v1 import setup_pair
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


class ManagedFenceTests(unittest.TestCase):
    def prepare(self, writer, item):
        txn = writer.begin_write()
        txn.enroll_peer(item.context.peer_identity)
        self.assertEqual(txn.reserve(item.context, item.revision), "RESERVED")
        self.assertIsNone(txn.acquire_fence(item))
        self.assertEqual(txn.prepare_intent(item), "PREPARED")
        txn.commit()

    def test_two_writers_rollback_and_durable_exclusion(self):
        for mode in ("DELETE", "WAL"):
            for role in Role:
                with self.subTest(mode=mode, role=role), tempfile.TemporaryDirectory() as tmp:
                    owner, auth, first, second = opened_pair(tmp)
                    try:
                        db = second._ManagedConnection__connection
                        db.execute("PRAGMA journal_mode=" + mode).close()
                        db.execute("PRAGMA busy_timeout=0").close()
                        first.initialize_schema(authority=auth, journal_mode=mode, with_intent=True)
                        item = replace(binding(), context=replace(binding().context, role=role))
                        self.prepare(first, item)
                        txn = first.begin_write()
                        self.assertEqual(txn.acquire_fence(item), 1)
                        self.assertIsNone(txn.acquire_fence(item))
                        with self.assertRaises(sqlite3.OperationalError) as caught:
                            second.begin_write()
                        self.assertEqual(caught.exception.sqlite_errorcode & 255, sqlite3.SQLITE_BUSY)
                        txn.rollback()
                        other = second.begin_write()
                        self.assertEqual(other.acquire_fence(item), 1)
                        other.commit()
                        check = first.begin_write()
                        self.assertIsNone(check.acquire_fence(item))
                        self.assertEqual(check.abort_reservation(item.context, 1), "RECOVERY_REQUIRED")
                        check.rollback()
                        self.assertEqual(db.execute("SELECT fence,state FROM intent").fetchall(),
                                         [(1, "PENDING")])
                    finally:
                        first.close()
                        second.close()
                        owner.close(authority=auth)

    def test_exact_binding_and_live_trust(self):
        with setup_pair("WAL") as (writer, _, auth):
            writer.initialize_schema(authority=auth, journal_mode="WAL", with_intent=True)
            item = binding()
            self.prepare(writer, item)
            txn = writer.begin_write()
            for bad in (replace(item, generation=2), replace(item, revision=2),
                        replace(item, installation_id=bytes(32)), replace(item, th5=bytes(64)),
                        replace(item, context=binding(2).context)):
                self.assertIsNone(txn.acquire_fence(bad))
            txn.revoke_peer(item.context.peer_identity)
            self.assertIsNone(txn.acquire_fence(item))
            txn.retrust_peer(item.context.peer_identity)
            self.assertIsNone(txn.acquire_fence(item))
            txn.rollback()
            txn = writer.begin_write()
            self.assertEqual(txn.acquire_fence(item), 1)
            txn.rollback()

    def test_recovery_and_terminal_states_never_reacquired(self):
        with setup_pair("DELETE") as (writer, db, auth):
            writer.initialize_schema(authority=auth, journal_mode="DELETE", with_intent=True)
            item = binding()
            self.prepare(writer, item)
            for sql in ("UPDATE replay SET state='RECOVERY'", "UPDATE replay SET state='CONSUMED'",
                        "UPDATE replay SET state='ABORTED'", "UPDATE intent SET fence=2",
                        "UPDATE intent SET state='COMMITTED'", "UPDATE intent SET state='ABORTED'"):
                with self.subTest(sql=sql):
                    txn = writer.begin_write()
                    writer._ManagedConnection__connection.execute(sql).close()
                    self.assertIsNone(txn.acquire_fence(item))
                    txn.rollback()
            self.assertEqual(db.execute("SELECT fence FROM intent").fetchone(), (0,))

    def test_authority_input_and_schema(self):
        with setup_pair("DELETE") as (writer, _, auth):
            writer.initialize_schema(authority=auth, journal_mode="DELETE")
            txn = writer.begin_write()
            with self.assertRaises(ValueError):
                txn.acquire_fence(binding().context)
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(writer).acquire_fence(binding())
            with self.assertRaises(SchemaVerificationError):
                txn.acquire_fence(binding())
            txn.rollback()
            with self.assertRaises(OwnershipInvalid):
                txn.acquire_fence(binding())
