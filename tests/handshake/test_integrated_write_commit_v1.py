import multiprocessing
import tempfile
import unittest
from unittest.mock import patch

from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_operation_lifecycle_v1 import LifecycleBusy
from integrated_ownership_v1 import OwnershipInvalid
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


def rows(connection):
    cursor = connection._ManagedConnection__connection.execute("SELECT n FROM sample")
    try:
        return cursor.fetchall()
    finally:
        cursor.close()


def prepare(writer, journal):
    raw = writer._ManagedConnection__connection
    cursor = raw.execute("PRAGMA journal_mode=" + journal)
    try:
        if cursor.fetchone()[0].upper() != journal:
            raise AssertionError("Requested journal mode unavailable")
    finally:
        cursor.close()
    raw.execute("CREATE TABLE sample (n INTEGER)").close()
    transaction = writer.begin_write()
    raw.execute("INSERT INTO sample VALUES (17)").close()
    return transaction


def verify_uncertainty(directory, stage, journal):
    check = unittest.TestCase()
    owner, _, writer, reader = opened_pair(directory)
    transaction = prepare(writer, journal)
    original = writer._commit_sql
    error = RuntimeError("injected completion failure")

    def fail():
        if stage == "after":
            original()
        raise error

    with patch.object(writer, "_commit_sql", side_effect=fail) as attempt:
        with check.assertRaises(RuntimeError) as caught:
            transaction.commit()
        check.assertIs(caught.exception, error)
        check.assertEqual(owner.state, "CLEANUP_FAILED")
        check.assertEqual(owner.active_count, 3)
        check.assertEqual(rows(reader), [(17,)] if stage == "after" else [])
        for retry in (transaction.commit, transaction.rollback, writer.begin_write):
            with check.assertRaises(OwnershipInvalid):
                retry()
        with check.assertRaises(LifecycleBusy):
            writer.close()
        attempt.assert_called_once_with()
    reader.close()
    check.assertEqual(owner.active_count, 2)


class WriteCommitTests(unittest.TestCase):
    def test_commit_visible_once_and_binding_retired(self):
        for journal in ("DELETE", "WAL"):
            with self.subTest(journal=journal), tempfile.TemporaryDirectory() as directory:
                owner, authority, writer, reader = opened_pair(directory)
                transaction = prepare(writer, journal)
                self.assertEqual(rows(reader), [])
                with self.assertRaises(OwnershipInvalid):
                    ManagedWriteTransaction(writer).commit()
                transaction.commit()
                self.assertEqual(rows(reader), [(17,)])
                self.assertEqual(owner.active_count, 2)
                for retry in (transaction.commit, transaction.rollback):
                    with self.assertRaises(OwnershipInvalid):
                        retry()
                writer.begin_write().rollback()
                writer.close()
                reader.close()
                owner.close(authority=authority)

    def test_uncertain_commit_blocks_retry(self):
        for journal in ("DELETE", "WAL"):
            for stage in ("before", "after"):
                with self.subTest(stage=stage, journal=journal), tempfile.TemporaryDirectory() as directory:
                    child = multiprocessing.get_context("spawn").Process(
                        target=verify_uncertainty, args=(directory, stage, journal)
                    )
                    child.start()
                    child.join(10)
                    if child.is_alive():
                        child.kill()
                        child.join()
                        self.fail("Commit scenario timed out")
                    self.assertEqual(child.exitcode, 0)
                    child.close()
