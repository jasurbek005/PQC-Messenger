"""Tests for managed SQLite schema verification (TR-019, TR-020, TR-021)."""

import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_managed_connection_v1 import (
    ManagedConnection,
    ManagedConnectionError,
    ManagedWriteTransaction,
)
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import (
    REFERENCE_SCHEMA_STATEMENTS,
    SchemaVerificationError,
)
from integrated_v1 import MAX_REVISION

MODES = ("DELETE", "WAL")
DDL_KEYWORDS = ("CREATE", "ALTER", "DROP")


def _configure_database(db_path: Path, mode: str, statements=()):
    db_path.touch(mode=0o600, exist_ok=False)
    db = sqlite3.connect(db_path, isolation_level=None)
    try:
        actual = db.execute(f"PRAGMA journal_mode={mode}").fetchone()[0]
        if actual.upper() != mode:
            raise RuntimeError(f"Expected {mode}, got {actual}")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        for stmt in statements:
            db.execute(stmt)
    finally:
        db.close()


def _open_writer(db_path: Path):
    authority = object()
    owner = DatabaseOwnership(db_path, authority=authority)
    owner.acquire(authority=authority)
    conn = ManagedConnection(owner, authority=authority)
    conn.open()
    return owner, conn, authority


def _raw_conn(conn: ManagedConnection) -> sqlite3.Connection:
    return getattr(conn, "_ManagedConnection__connection")


class ManagedSchemaVerificationTests(unittest.TestCase):
    def test_matching_populated_schema_passes_without_ddl_in_delete_and_wal(self):
        peer_a = b"A" * 1984
        peer_b = b"B" * 1984
        local_id = b"L" * 1984
        replay_key = b"K" * 32
        handshake_id = b"H" * 32

        for mode in MODES:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                db_path = Path(tmp) / f"matching_{mode.lower()}.sqlite"
                _configure_database(db_path, mode, REFERENCE_SCHEMA_STATEMENTS)

                seed = sqlite3.connect(db_path, isolation_level=None)
                try:
                    seed.execute("PRAGMA foreign_keys=ON")
                    seed.execute(
                        "INSERT INTO trust(peer, revision, trusted, exhausted) VALUES(?, 3, 1, 0)",
                        (peer_a,),
                    )
                    seed.execute(
                        "INSERT INTO trust(peer, revision, trusted, exhausted) VALUES(?, ?, 0, 1)",
                        (peer_b, MAX_REVISION),
                    )
                    seed.execute(
                        "INSERT INTO replay(replay_key, role, local_identity, peer, handshake_id, revision, state) "
                        "VALUES(?, 1, ?, ?, ?, 3, 'RESERVED')",
                        (replay_key, local_id, peer_a, handshake_id),
                    )
                finally:
                    seed.close()

                owner, writer, authority = _open_writer(db_path)
                traced = []
                try:
                    _raw_conn(writer).set_trace_callback(traced.append)
                    txn = writer.begin_write()
                    txn.verify_schema()
                    self.assertEqual(txn.trust_snapshot(peer_a), (3, 1, 0))
                    txn.commit()
                    _raw_conn(writer).set_trace_callback(None)
                finally:
                    writer.close()
                    owner.close(authority=authority)

                for stmt in traced:
                    upper = stmt.lstrip().upper()
                    for kw in DDL_KEYWORDS:
                        self.assertFalse(
                            upper.startswith(kw),
                            f"Unexpected DDL executed during verify_schema: {stmt}",
                        )

                observer = sqlite3.connect(db_path, isolation_level=None)
                try:
                    self.assertEqual(
                        observer.execute(
                            "SELECT peer, revision, trusted, exhausted FROM trust ORDER BY peer"
                        ).fetchall(),
                        [(peer_a, 3, 1, 0), (peer_b, MAX_REVISION, 0, 1)],
                    )
                    self.assertEqual(
                        observer.execute(
                            "SELECT replay_key, role, local_identity, peer, handshake_id, revision, state FROM replay"
                        ).fetchall(),
                        [(replay_key, 1, local_id, peer_a, handshake_id, 3, "RESERVED")],
                    )
                    self.assertEqual(
                        observer.execute("PRAGMA integrity_check").fetchall(),
                        [("ok",)],
                    )
                finally:
                    observer.close()

    def test_empty_schema_rejected_without_ddl_in_delete_and_wal(self):
        for mode in MODES:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                db_path = Path(tmp) / f"empty_{mode.lower()}.sqlite"
                _configure_database(db_path, mode)

                owner, writer, authority = _open_writer(db_path)
                traced = []
                try:
                    _raw_conn(writer).set_trace_callback(traced.append)
                    txn = writer.begin_write()
                    with self.assertRaises(SchemaVerificationError) as ctx:
                        txn.verify_schema()
                    self.assertEqual(ctx.exception.category, "EMPTY_SCHEMA")
                    txn.rollback()
                    _raw_conn(writer).set_trace_callback(None)
                finally:
                    writer.close()
                    owner.close(authority=authority)

                for stmt in traced:
                    upper = stmt.lstrip().upper()
                    for kw in DDL_KEYWORDS:
                        self.assertFalse(upper.startswith(kw))

                observer = sqlite3.connect(db_path, isolation_level=None)
                try:
                    self.assertEqual(
                        observer.execute(
                            "SELECT name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
                        ).fetchall(),
                        [],
                    )
                finally:
                    observer.close()

    def test_partial_and_mismatched_schema_variants_rejected(self):
        trust_stmt, replay_stmt, index_stmt = REFERENCE_SCHEMA_STATEMENTS

        variants = [
            ("PARTIAL_SCHEMA", (trust_stmt,)),
            ("PARTIAL_SCHEMA", (trust_stmt, replay_stmt)),
            (
                "DEFINITION_MISMATCH",
                (trust_stmt.replace(") STRICT", ")"), replay_stmt, index_stmt),
            ),
            (
                "DEFINITION_MISMATCH",
                (
                    trust_stmt.replace(",\n\n    CHECK(exhausted=0 OR trusted=0)", ""),
                    replay_stmt,
                    index_stmt,
                ),
            ),
            (
                "DEFINITION_MISMATCH",
                (
                    trust_stmt,
                    replay_stmt.replace("REFERENCES trust(peer)", ""),
                    index_stmt,
                ),
            ),
            (
                "DEFINITION_MISMATCH",
                (
                    trust_stmt,
                    replay_stmt.replace(",\n\n    UNIQUE(role,local_identity,peer,handshake_id)", ""),
                    index_stmt,
                ),
            ),
            (
                "DEFINITION_MISMATCH",
                (
                    trust_stmt,
                    replay_stmt.replace(
                        "role INTEGER NOT NULL\n        CHECK(role IN (1,2)),\n\n    local_identity BLOB NOT NULL\n        CHECK(length(local_identity)=1984),",
                        "local_identity BLOB NOT NULL\n        CHECK(length(local_identity)=1984),\n\n    role INTEGER NOT NULL\n        CHECK(role IN (1,2)),",
                    ),
                    index_stmt,
                ),
            ),
            (
                "DEFINITION_MISMATCH",
                (
                    trust_stmt,
                    replay_stmt,
                    "CREATE INDEX replay_peer_state ON replay(state,peer)",
                ),
            ),
        ]

        for mode in MODES:
            for expected_category, statements in variants:
                with self.subTest(mode=mode, category=expected_category), tempfile.TemporaryDirectory() as tmp:
                    db_path = Path(tmp) / "variant.sqlite"
                    _configure_database(db_path, mode, statements)
                    owner, writer, authority = _open_writer(db_path)
                    try:
                        txn = writer.begin_write()
                        with self.assertRaises(SchemaVerificationError) as ctx:
                            txn.verify_schema()
                        self.assertEqual(ctx.exception.category, expected_category)
                        txn.rollback()
                    finally:
                        writer.close()
                        owner.close(authority=authority)

    def test_unexpected_objects_and_rewritten_definitions_rejected(self):
        trust_stmt, replay_stmt, index_stmt = REFERENCE_SCHEMA_STATEMENTS
        cases = [
            (
                "UNEXPECTED_OBJECT",
                (
                    trust_stmt,
                    replay_stmt,
                    index_stmt,
                    "CREATE TABLE extra_tbl (id INTEGER PRIMARY KEY) STRICT",
                ),
            ),
            (
                "UNEXPECTED_OBJECT",
                (
                    trust_stmt,
                    replay_stmt,
                    index_stmt,
                    "CREATE VIEW trust_view AS SELECT peer FROM trust",
                ),
            ),
            (
                "UNEXPECTED_OBJECT",
                (
                    trust_stmt,
                    replay_stmt,
                    index_stmt,
                    "CREATE TRIGGER trust_trg AFTER INSERT ON trust BEGIN SELECT 1; END",
                ),
            ),
            (
                "UNEXPECTED_OBJECT",
                (
                    trust_stmt,
                    replay_stmt,
                    index_stmt,
                    "CREATE INDEX extra_idx ON trust(trusted)",
                ),
            ),
            (
                "DEFINITION_MISMATCH",
                (
                    trust_stmt,
                    replay_stmt,
                    "CREATE INDEX replay_peer_state ON replay(peer, state)",
                ),
            ),
        ]

        for mode in MODES:
            for expected_category, statements in cases:
                with self.subTest(mode=mode, category=expected_category), tempfile.TemporaryDirectory() as tmp:
                    db_path = Path(tmp) / "unexpected.sqlite"
                    _configure_database(db_path, mode, statements)
                    owner, writer, authority = _open_writer(db_path)
                    try:
                        txn = writer.begin_write()
                        with self.assertRaises(SchemaVerificationError) as ctx:
                            txn.verify_schema()
                        self.assertEqual(ctx.exception.category, expected_category)
                        txn.rollback()
                    finally:
                        writer.close()
                        owner.close(authority=authority)

    def test_unauthorized_or_inactive_transaction_rejected_before_sql(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "auth.sqlite"
            _configure_database(db_path, "WAL", REFERENCE_SCHEMA_STATEMENTS)
            owner, writer, authority = _open_writer(db_path)
            traced = []
            try:
                _raw_conn(writer).set_trace_callback(traced.append)
                forged = ManagedWriteTransaction(writer)
                with self.assertRaises(OwnershipInvalid):
                    forged.verify_schema()
                self.assertEqual(traced, [])

                txn = writer.begin_write()
                txn.rollback()
                traced.clear()
                with self.assertRaises(OwnershipInvalid):
                    txn.verify_schema()
                self.assertEqual(traced, [])

                txn2 = writer.begin_write()
                thread_errors = []

                def worker():
                    try:
                        txn2.verify_schema()
                    except BaseException as exc:
                        thread_errors.append(exc)

                t = threading.Thread(target=worker)
                t.start()
                t.join()
                self.assertEqual(len(thread_errors), 1)
                self.assertIsInstance(thread_errors[0], ManagedConnectionError)
                txn2.rollback()
                _raw_conn(writer).set_trace_callback(None)
            finally:
                writer.close()
                owner.close(authority=authority)


if __name__ == "__main__":
    unittest.main()
