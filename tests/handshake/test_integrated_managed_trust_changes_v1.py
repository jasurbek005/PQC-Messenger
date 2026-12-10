import tempfile
import unittest

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


class ManagedTrustChangesTests(unittest.TestCase):
    def initialize(self, directory, mode):
        owner, authority, writer, observer = opened_pair(directory)
        self.addCleanup(owner.close, authority=authority)
        self.addCleanup(writer.close)
        self.addCleanup(observer.close)
        db = observer._ManagedConnection__connection
        cursor = db.execute("PRAGMA journal_mode=" + mode)
        self.assertEqual(cursor.fetchone()[0].upper(), mode)
        cursor.close()
        db.execute(
            "CREATE TABLE trust(peer BLOB PRIMARY KEY, revision INTEGER, "
            "trusted INTEGER, exhausted INTEGER) STRICT"
        ).close()
        return writer, observer

    def test_changes_are_atomic_and_idempotent(self):
        peer = bytes(1984)
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode):
                directory = tempfile.TemporaryDirectory()
                self.addCleanup(directory.cleanup)
                writer, observer = self.initialize(directory.name, mode)
                seed = writer.begin_write()
                self.assertFalse(seed.revoke_peer(peer))
                self.assertFalse(seed.retrust_peer(peer))
                seed.enroll_peer(peer)
                seed.commit()
                txn = writer.begin_write()
                self.assertTrue(txn.revoke_peer(peer))
                self.assertFalse(txn.revoke_peer(peer))
                self.assertEqual(txn.trust_snapshot(peer), (2, 0, 0))
                self.assertTrue(txn.retrust_peer(peer))
                self.assertFalse(txn.retrust_peer(peer))
                self.assertEqual(txn.trust_snapshot(peer), (3, 1, 0))
                txn.rollback()
                other = observer.begin_write()
                self.assertEqual(other.trust_snapshot(peer), (1, 1, 0))
                other.revoke_peer(peer)
                other.commit()
                txn = writer.begin_write()
                self.assertEqual(txn.trust_snapshot(peer), (2, 0, 0))
                txn.rollback()

    def test_maximum_revision_rules(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        writer, observer = self.initialize(directory.name, "WAL")
        db = observer._ManagedConnection__connection
        maximum = 2**63 - 1
        for trusted in (0, 1):
            for restore in (False, True):
                with self.subTest(trusted=trusted, restore=restore):
                    peer = bytes([trusted * 2 + int(restore)]) * 1984
                    db.execute("INSERT INTO trust VALUES (?,?,?,0)", (peer, maximum, trusted)).close()
                    txn = writer.begin_write()
                    result = txn.retrust_peer(peer) if restore else txn.revoke_peer(peer)
                    self.assertEqual(result, not restore)
                    expected = (maximum, 1, 0) if restore and trusted else (maximum, 0, 1)
                    self.assertEqual(txn.trust_snapshot(peer), expected)
                    txn.commit()
                    verify = observer.begin_write()
                    self.assertEqual(verify.trust_snapshot(peer), expected)
                    if expected[2]:
                        self.assertFalse(verify.revoke_peer(peer))
                        self.assertFalse(verify.retrust_peer(peer))
                    verify.rollback()

    def test_invalid_calls_rejected_before_sql(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        writer, _ = self.initialize(directory.name, "DELETE")
        txn = writer.begin_write()
        traces = []
        writer._ManagedConnection__connection.set_trace_callback(traces.append)
        for name in ("revoke_peer", "retrust_peer"):
            with self.assertRaises(ValueError):
                getattr(txn, name)(bytearray(1984))
            with self.assertRaises(OwnershipInvalid):
                getattr(ManagedWriteTransaction(writer), name)(bytes(1984))
        self.assertEqual(traces, [])
        txn.rollback()
