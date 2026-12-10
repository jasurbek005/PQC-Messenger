import tempfile
import unittest

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


class ManagedEnrollTests(unittest.TestCase):
    def test_commit_rollback_and_duplicate(self):
        peer = bytes(1984)
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                owner, authority, writer, reader = opened_pair(directory)
                db = reader._ManagedConnection__connection
                cursor = db.execute("PRAGMA journal_mode=" + mode)
                self.assertEqual(cursor.fetchone()[0].upper(), mode)
                cursor.close()
                db.execute(
                    "CREATE TABLE trust(peer BLOB PRIMARY KEY, revision INTEGER, "
                    "trusted INTEGER, exhausted INTEGER) STRICT"
                ).close()

                def snapshot():
                    cursor = db.execute("SELECT revision,trusted,exhausted FROM trust")
                    try:
                        return cursor.fetchall()
                    finally:
                        cursor.close()

                pending = writer.begin_write()
                self.assertTrue(pending.enroll_peer(peer))
                self.assertFalse(pending.enroll_peer(peer))
                self.assertEqual(snapshot(), [])
                pending.rollback()
                self.assertEqual(snapshot(), [])
                pending = writer.begin_write()
                self.assertTrue(pending.enroll_peer(peer))
                pending.commit()
                self.assertEqual(snapshot(), [(1, 1, 0)])
                db.execute("UPDATE trust SET trusted=0,revision=2").close()
                duplicate = writer.begin_write()
                self.assertFalse(duplicate.enroll_peer(peer))
                duplicate.commit()
                self.assertEqual(snapshot(), [(2, 0, 0)])
                writer.close()
                reader.close()
                owner.close(authority=authority)

    def test_invalid_and_foreign_calls_do_not_execute_sql(self):
        class DerivedBytes(bytes):
            pass

        with tempfile.TemporaryDirectory() as directory:
            owner, authority, writer, reader = opened_pair(directory)
            pending = writer.begin_write()
            statements = []
            writer._ManagedConnection__connection.set_trace_callback(statements.append)
            for invalid in (b"", bytearray(1984), DerivedBytes(1984), bytes(1985)):
                with self.assertRaises(ValueError):
                    pending.enroll_peer(invalid)
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(writer).enroll_peer(bytes(1984))
            self.assertEqual(statements, [])
            pending.rollback()
            with self.assertRaises(OwnershipInvalid):
                pending.enroll_peer(bytes(1984))
            self.assertEqual(statements, ["ROLLBACK"])
            writer.close()
            reader.close()
            owner.close(authority=authority)
