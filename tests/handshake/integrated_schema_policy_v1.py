"""Managed SQLite schema verification policy.

Linux host research only.
Verifies main schema exact match against the pinned handshake reference schema
without executing stored schema SQL or issuing DDL.
"""

import sqlite3


REFERENCE_SCHEMA_STATEMENTS = (
    """
CREATE TABLE trust (
    peer BLOB PRIMARY KEY
        CHECK(length(peer)=1984),

    revision INTEGER NOT NULL
        CHECK(revision BETWEEN 1 AND 9223372036854775807),

    trusted INTEGER NOT NULL
        CHECK(trusted IN (0,1)),

    exhausted INTEGER NOT NULL DEFAULT 0
        CHECK(exhausted IN (0,1)),

    CHECK(exhausted=0 OR trusted=0)
) STRICT
""".strip(),
    """
CREATE TABLE replay (
    replay_key BLOB PRIMARY KEY
        CHECK(length(replay_key)=32),

    role INTEGER NOT NULL
        CHECK(role IN (1,2)),

    local_identity BLOB NOT NULL
        CHECK(length(local_identity)=1984),

    peer BLOB NOT NULL
        REFERENCES trust(peer),

    handshake_id BLOB NOT NULL
        CHECK(length(handshake_id)=32),

    revision INTEGER NOT NULL
        CHECK(revision BETWEEN 1 AND 9223372036854775807),

    state TEXT NOT NULL
        CHECK(state IN (
            'RESERVED',
            'RECOVERY',
            'CONSUMED',
            'ABORTED'
        )),

    CHECK(local_identity != peer),

    UNIQUE(role,local_identity,peer,handshake_id)
) STRICT
""".strip(),
    """
CREATE INDEX replay_peer_state
ON replay(peer,state)
""".strip(),
)

INTENT_SCHEMA = """CREATE TABLE intent (
    replay_key BLOB PRIMARY KEY
        REFERENCES replay(replay_key),

    installation_id BLOB UNIQUE NOT NULL
        CHECK(length(installation_id)=32),

    sid TEXT UNIQUE NOT NULL
        CHECK(length(sid)=64),

    th5 BLOB NOT NULL
        CHECK(length(th5)=64),

    generation INTEGER NOT NULL
        CHECK(generation>=1),

    revision INTEGER NOT NULL
        CHECK(revision>=1),

    fence INTEGER NOT NULL DEFAULT 0
        CHECK(fence>=0),

    state TEXT NOT NULL
        CHECK(state IN (
            'PENDING',
            'COMMITTED',
            'ABORTED'
        ))
) STRICT"""

SESSION_SCHEMA = (
    """CREATE TABLE session (
    sid TEXT PRIMARY KEY
        REFERENCES intent(sid),

    replay_key BLOB UNIQUE NOT NULL
        REFERENCES replay(replay_key),

    peer BLOB NOT NULL
        REFERENCES trust(peer),

    revision INTEGER NOT NULL
        CHECK(revision>=1),

    role INTEGER NOT NULL
        CHECK(role IN (1,2)),

    th5 BLOB NOT NULL
        CHECK(length(th5)=64),

    state TEXT NOT NULL
        CHECK(state IN ('ACTIVE','REVOKED'))
) STRICT""",
    """CREATE TABLE wrapped_keys (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    blob BLOB NOT NULL
        CHECK(length(blob)=94)
) STRICT""",
    """CREATE TABLE outgoing (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    next_counter INTEGER NOT NULL
        CHECK(next_counter>=0)
) STRICT""",
    """CREATE TABLE incoming (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    last_counter INTEGER
        CHECK(last_counter>=0)
) STRICT""",
    """CREATE TABLE completion (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    m3 BLOB NOT NULL
        CHECK(length(m3)=76),

    m4 BLOB NOT NULL
        CHECK(length(m4)=76),

    expires_ms INTEGER NOT NULL
        CHECK(expires_ms>=1)
) STRICT""",
    """CREATE INDEX session_peer_state
ON session(peer,state)""",
)
KEY_CHECK_SCHEMA = """CREATE TABLE key_check (
    id INTEGER PRIMARY KEY CHECK(id=1),
    proof BLOB NOT NULL CHECK(length(proof)=28)
) STRICT"""

_SESSION_TABLES = ("session", "wrapped_keys", "outgoing", "incoming", "completion")
_SESSION_KEYS = frozenset(("table", name) for name in _SESSION_TABLES) | {
    ("index", "session_peer_state")
}

_EXPECTED_OBJECT_KEYS = frozenset(
    {
        ("table", "trust"),
        ("table", "replay"),
        ("index", "replay_peer_state"),
    }
)


class SchemaVerificationError(RuntimeError):
    """Raised when main schema does not match the pinned reference schema."""

    def __init__(self, category, object_name, detail):
        self.category = category
        self.object_name = object_name
        self.detail = detail
        super().__init__(f"{category} ({object_name}): {detail}")


def _fetch_all(connection, query, params=()):
    cursor = connection.execute(query, params)
    try:
        return cursor.fetchall()
    finally:
        cursor.close()


def _collect_schema_snapshot(connection):
    rows = _fetch_all(
        connection,
        "SELECT type, name, tbl_name, sql "
        "FROM main.sqlite_schema "
        "WHERE lower(substr(name, 1, 7)) != 'sqlite_' "
        "ORDER BY type, name",
    )
    objects = {}
    for obj_type, name, tbl_name, sql in rows:
        objects[(obj_type, name)] = (tbl_name, sql)

    table_list = {
        row[1]: row
        for row in _fetch_all(connection, "PRAGMA main.table_list")
        if not row[1].startswith("sqlite_")
    }

    tables = {}
    for table_name in ("trust", "replay", "intent", "key_check", *_SESSION_TABLES):
        if ("table", table_name) not in objects:
            continue
        columns = tuple(
            _fetch_all(connection, f"PRAGMA main.table_xinfo({table_name})")
        )
        foreign_keys = tuple(
            _fetch_all(connection, f"PRAGMA main.foreign_key_list({table_name})")
        )
        raw_indexes = _fetch_all(
            connection, f"PRAGMA main.index_list({table_name})"
        )
        indexes = []
        for idx_row in raw_indexes:
            idx_name = idx_row[1]
            idx_xinfo = tuple(
                _fetch_all(connection, "SELECT * FROM pragma_index_xinfo(?, 'main') ORDER BY seqno", (idx_name,))
            )
            normalized_name = (
                "<autoindex>"
                if idx_name.startswith("sqlite_autoindex_")
                else idx_name
            )
            indexes.append(
                (
                    normalized_name,
                    idx_row[2],  # unique
                    idx_row[3],  # origin
                    idx_row[4],  # partial
                    idx_xinfo,
                )
            )
        indexes.sort()
        tables[table_name] = {
            "table_list": table_list.get(table_name),
            "columns": columns,
            "foreign_keys": foreign_keys,
            "indexes": tuple(indexes),
        }

    return objects, tables


def _build_reference_snapshot():
    ref = sqlite3.connect(":memory:", isolation_level=None)
    try:
        _fetch_all(ref, "PRAGMA foreign_keys=ON")
        for statement in (*REFERENCE_SCHEMA_STATEMENTS, INTENT_SCHEMA, *SESSION_SCHEMA, KEY_CHECK_SCHEMA):
            _fetch_all(ref, statement)
        return _collect_schema_snapshot(ref)
    finally:
        ref.close()


_REFERENCE_OBJECTS, _REFERENCE_TABLES = _build_reference_snapshot()


def verify_main_schema(connection, *, require_sessions=False):
    """Verify main schema against the pinned reference schema in an active transaction."""
    if not connection.in_transaction:
        raise SchemaVerificationError(
            "TRANSACTION_REQUIRED",
            "main",
            "Schema verification requires an active transaction",
        )

    actual_objects, actual_tables = _collect_schema_snapshot(connection)

    if not actual_objects:
        raise SchemaVerificationError(
            "EMPTY_SCHEMA",
            "main",
            "Application schema is empty",
        )

    actual_keys = frozenset(actual_objects.keys())
    has_intent = ("table", "intent") in actual_keys
    expected_keys = _EXPECTED_OBJECT_KEYS
    if has_intent:
        expected_keys = expected_keys | {("table", "intent")}
    if ("table", "key_check") in actual_keys:
        expected_keys = expected_keys | {("table", "key_check")}
        require_sessions = True
    if require_sessions or actual_keys & _SESSION_KEYS:
        expected_keys = expected_keys | _SESSION_KEYS | {("table", "intent")}
    unexpected = sorted(actual_keys - expected_keys)
    if unexpected:
        obj_type, obj_name = unexpected[0]
        raise SchemaVerificationError(
            "UNEXPECTED_OBJECT",
            f"{obj_type}:{obj_name}",
            "Unexpected application schema object present",
        )

    missing = sorted(expected_keys - actual_keys)
    if missing:
        obj_type, obj_name = missing[0]
        raise SchemaVerificationError(
            "PARTIAL_SCHEMA",
            f"{obj_type}:{obj_name}",
            "Required schema object is missing",
        )

    for key in sorted(expected_keys):
        obj_type, obj_name = key
        expected_tbl, expected_sql = _REFERENCE_OBJECTS[key]
        actual_tbl, actual_sql = actual_objects[key]
        if actual_tbl != expected_tbl or actual_sql != expected_sql:
            raise SchemaVerificationError(
                "DEFINITION_MISMATCH",
                f"{obj_type}:{obj_name}",
                "Stored schema definition does not match pinned reference",
            )

    for table_name in sorted(name for kind, name in expected_keys if kind == "table"):
        expected_meta = _REFERENCE_TABLES[table_name]
        actual_meta = actual_tables[table_name]
        if actual_meta["table_list"] != expected_meta["table_list"]:
            raise SchemaVerificationError(
                "METADATA_MISMATCH",
                f"table:{table_name}",
                "Table metadata or STRICT flag mismatch",
            )
        if actual_meta["columns"] != expected_meta["columns"]:
            raise SchemaVerificationError(
                "METADATA_MISMATCH",
                f"table:{table_name}",
                "Column order, type, nullability, default, or primary key mismatch",
            )
        if actual_meta["foreign_keys"] != expected_meta["foreign_keys"]:
            raise SchemaVerificationError(
                "METADATA_MISMATCH",
                f"table:{table_name}",
                "Foreign key constraint mismatch",
            )
        if actual_meta["indexes"] != expected_meta["indexes"]:
            raise SchemaVerificationError(
                "METADATA_MISMATCH",
                f"table:{table_name}",
                "Index or UNIQUE constraint metadata mismatch",
            )


    return has_intent


def initialize_main_schema(connection, journal_mode, *, with_intent=False, with_sessions=False):
    """Prepare the pinned schema inside a caller-owned write transaction."""
    if not connection.in_transaction:
        raise SchemaVerificationError("TRANSACTION_REQUIRED", "main", "No active transaction")
    for pragma, expected in (
        ("journal_mode", journal_mode.lower()), ("foreign_keys", 1), ("synchronous", 2)
    ):
        actual = _fetch_all(connection, f"PRAGMA main.{pragma}")
        if actual != [(expected,)]:
            raise SchemaVerificationError("CONFIGURATION_MISMATCH", pragma, f"Expected {expected}")
    changed = False
    try:
        has_intent = verify_main_schema(connection)
    except SchemaVerificationError as exc:
        if exc.category != "EMPTY_SCHEMA":
            raise
        for statement in REFERENCE_SCHEMA_STATEMENTS:
            _fetch_all(connection, statement)
        has_intent = False
        changed = True
    if (with_intent or with_sessions) and not has_intent:
        _fetch_all(connection, INTENT_SCHEMA)
        changed = True
    if with_sessions and not _fetch_all(
        connection, "SELECT 1 FROM main.sqlite_schema WHERE name='session'"
    ):
        for statement in SESSION_SCHEMA:
            _fetch_all(connection, statement)
        changed = True
    if not verify_main_schema(connection, require_sessions=with_sessions) and with_intent:
        raise SchemaVerificationError("PARTIAL_SCHEMA", "intent", "Missing intent table")
    return changed
