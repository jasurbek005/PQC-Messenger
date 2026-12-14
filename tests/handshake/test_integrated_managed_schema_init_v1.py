import sqlite3
import tempfile
import unittest
from contextlib import closing, contextmanager

from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from test_integrated_pre_sql_transaction_token_v1 import opened_pair


@contextmanager
def setup_pair(mode):
    with tempfile.TemporaryDirectory() as directory:
        owner, auth, writer, observer = opened_pair(directory)
        raw = observer._ManagedConnection__connection
        try:
            with closing(raw.execute("PRAGMA journal_mode=" + mode)) as cur:
                assert cur.fetchone()[0].upper() == mode
            yield writer, raw, auth
        finally:
            writer.close()
            observer.close()
            owner.close(authority=auth)


class SchemaInitTests(unittest.TestCase):
    def test_create_verify_and_use(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), setup_pair(mode) as (writer, _, auth):
                self.assertTrue(writer.initialize_schema(authority=auth, journal_mode=mode))
                traces = []
                writer._ManagedConnection__connection.set_trace_callback(traces.append)
                self.assertFalse(writer.initialize_schema(authority=auth, journal_mode=mode))
                self.assertFalse(any(sql.lstrip().upper().startswith("CREATE") for sql in traces))
                txn = writer.begin_write()
                self.assertEqual(txn.pending_count(), 0)
                txn.rollback()

    def test_failure_between_tables_rolls_back_then_allows_retry(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), setup_pair(mode) as (writer, observer, auth):
                raw = writer._ManagedConnection__connection
                attempted = []

                def authorize(action, name, arg, database, source):
                    if action == sqlite3.SQLITE_CREATE_TABLE:
                        attempted.append(name)
                        if name == "replay":
                            return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK

                raw.set_authorizer(authorize)
                try:
                    with self.assertRaises(sqlite3.DatabaseError):
                        writer.initialize_schema(authority=auth, journal_mode=mode)
                finally:
                    raw.set_authorizer(None)
                self.assertEqual(attempted, ["trust", "replay"])
                with closing(observer.execute("SELECT name FROM main.sqlite_schema")) as cursor:
                    self.assertEqual(cursor.fetchall(), [])
                self.assertTrue(writer.initialize_schema(authority=auth, journal_mode=mode))

    def test_authority_mode_and_partial_schema(self):
        with setup_pair("DELETE") as (writer, observer, auth):
            with self.assertRaises(OwnershipInvalid):
                writer.initialize_schema(authority=object(), journal_mode="DELETE")
            with self.assertRaises(SchemaVerificationError) as caught:
                writer.initialize_schema(authority=auth, journal_mode="WAL")
            self.assertEqual(caught.exception.category, "CONFIGURATION_MISMATCH")
            observer.execute("CREATE TABLE trust(peer BLOB)").close()
            with self.assertRaises(SchemaVerificationError) as caught:
                writer.initialize_schema(authority=auth, journal_mode="DELETE")
            self.assertEqual(caught.exception.category, "PARTIAL_SCHEMA")
            with closing(observer.execute("SELECT name FROM main.sqlite_schema")) as cursor:
                self.assertEqual(cursor.fetchall(), [("trust",)])
