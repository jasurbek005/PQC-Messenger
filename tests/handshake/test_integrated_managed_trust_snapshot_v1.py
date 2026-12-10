import tempfile
import unittest

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


class ManagedTrustSnapshotTests(unittest.TestCase):
    def test_snapshot_follows_transaction_visibility(self):
        peer = bytes(1984)
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                owner, authority, first, second = opened_pair(directory)
                db = second._ManagedConnection__connection
                cursor = db.execute("PRAGMA journal_mode=" + mode)
                self.assertEqual(cursor.fetchone()[0].upper(), mode)
                cursor.close()
                db.execute(
                    "CREATE TABLE trust(peer BLOB PRIMARY KEY, revision INTEGER, "
                    "trusted INTEGER, exhausted INTEGER) STRICT"
                ).close()
                txn = first.begin_write()
                self.assertIsNone(txn.trust_snapshot(peer))
                txn.enroll_peer(peer)
                self.assertEqual(txn.trust_snapshot(peer), (1, 1, 0))
                self.assertIsNone(txn.trust_snapshot(bytes([1]) * 1984))
                txn.rollback()
                txn = second.begin_write()
                self.assertIsNone(txn.trust_snapshot(peer))
                txn.enroll_peer(peer)
                txn.commit()
                txn = first.begin_write()
                self.assertEqual(txn.trust_snapshot(peer), (1, 1, 0))
                txn.rollback()
                db.execute("UPDATE trust SET revision=8,trusted=0,exhausted=1").close()
                txn = first.begin_write()
                self.assertEqual(txn.trust_snapshot(peer), (8, 0, 1))
                txn.rollback()
                first.close()
                second.close()
                owner.close(authority=authority)

    def test_snapshot_rejects_invalid_input_and_handles_before_sql(self):
        with tempfile.TemporaryDirectory() as directory:
            owner, authority, first, second = opened_pair(directory)
            txn = first.begin_write()
            statements = []
            first._ManagedConnection__connection.set_trace_callback(statements.append)
            with self.assertRaises(ValueError):
                txn.trust_snapshot(bytearray(1984))
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(first).trust_snapshot(bytes(1984))
            self.assertEqual(statements, [])
            txn.rollback()
            with self.assertRaises(OwnershipInvalid):
                txn.trust_snapshot(bytes(1984))
            self.assertEqual(statements, ["ROLLBACK"])
            first.close()
            second.close()
            owner.close(authority=authority)
