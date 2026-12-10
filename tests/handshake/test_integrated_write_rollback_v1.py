import multiprocessing
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_operation_lifecycle_v1 import LifecycleBusy
from integrated_ownership_v1 import OwnershipInvalid
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


def uncertain_rollback(directory):
    check = unittest.TestCase()
    owner, authority, first, healthy = opened_pair(directory)
    transaction = first.begin_write()
    rollback = first._rollback_sql

    def after_effect():
        rollback()
        raise RuntimeError("lost rollback acknowledgement")

    with patch.object(first, "_rollback_sql", side_effect=after_effect):
        with check.assertRaisesRegex(RuntimeError, "lost rollback acknowledgement"):
            transaction.rollback()
    check.assertEqual(owner.state, "CLEANUP_FAILED")
    check.assertEqual(owner.active_count, 3)
    with check.assertRaises(OwnershipInvalid):
        transaction.rollback()
    with check.assertRaises(LifecycleBusy):
        first.close()
    healthy.close()
    check.assertEqual(owner.active_count, 2)


class WriteRollbackTests(unittest.TestCase):
    def test_rollback_reverts_sqlite_write(self):
        with tempfile.TemporaryDirectory() as directory:
            owner, authority, connection, other = opened_pair(directory)
            raw = connection._ManagedConnection__connection
            raw.execute("CREATE TABLE sample (n INTEGER)").close()
            transaction = connection.begin_write()
            self.assertTrue(raw.in_transaction)
            self.assertEqual(owner.active_count, 3)
            raw.execute("INSERT INTO sample VALUES (1)").close()
            with self.assertRaises(LifecycleBusy):
                connection.begin_write()
            with self.assertRaises(LifecycleBusy):
                connection.close()
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(connection).rollback()
            transaction.rollback()
            self.assertFalse(raw.in_transaction)
            self.assertEqual(owner.active_count, 2)
            with self.assertRaises(OwnershipInvalid):
                transaction.rollback()
            cursor = raw.execute("SELECT count(*) FROM sample")
            self.assertEqual(cursor.fetchone(), (0,))
            cursor.close()
            connection.close()
            other.close()
            owner.close(authority=authority)

    def test_writer_contention_releases_rejected_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            owner, authority, first, second = opened_pair(directory)
            second._ManagedConnection__connection.execute("PRAGMA busy_timeout=0").close()
            active = first.begin_write()
            with self.assertRaises(sqlite3.OperationalError) as caught:
                second.begin_write()
            self.assertEqual(caught.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
            self.assertEqual(owner.active_count, 3)
            active.rollback()
            second.begin_write().rollback()
            second.close()
            first.close()
            owner.close(authority=authority)

    def test_uncertain_rollback_retains_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            child = multiprocessing.get_context("spawn").Process(
                target=uncertain_rollback, args=(directory,)
            )
            child.start()
            child.join(10)
            if child.is_alive():
                child.kill()
                child.join()
                self.fail("Rollback scenario timed out")
            self.assertEqual(child.exitcode, 0)
            child.close()
