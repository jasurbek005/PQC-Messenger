"""Unified durable handshake research store.

Host SQLite reference only.
Not an Android Room implementation.
Not approved for production use.
"""

import sqlite3

from contextlib import closing, contextmanager

from integrated_trust_sql_v1 import ENROLL_PEER, TRUST_SNAPSHOT, update_trust
from integrated_v1 import (
    ContextIdentity,
    Role,
    MAX_REVISION,
    GLOBAL_LIMIT,
    PEER_LIMIT,
    require_bytes,
    require_revision,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS trust (
    peer BLOB PRIMARY KEY
        CHECK(length(peer)=1984),

    revision INTEGER NOT NULL
        CHECK(revision BETWEEN 1 AND 9223372036854775807),

    trusted INTEGER NOT NULL
        CHECK(trusted IN (0,1)),

    exhausted INTEGER NOT NULL DEFAULT 0
        CHECK(exhausted IN (0,1)),

    CHECK(exhausted=0 OR trusted=0)
) STRICT;

CREATE TABLE IF NOT EXISTS replay (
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
) STRICT;

CREATE INDEX IF NOT EXISTS replay_peer_state
ON replay(peer,state);
"""


def reserve_in_transaction(db, context, revision):
    """Apply the replay admission rules inside the caller's write transaction."""
    if not db.in_transaction:
        raise RuntimeError("Replay reservation requires an active transaction")
    peer = context.peer_identity
    key = context.replay_key
    with closing(db.execute(
        "SELECT revision,trusted,exhausted FROM main.trust WHERE peer=?", (peer,)
    )) as cursor:
        if cursor.fetchone() != (revision, 1, 0):
            return "UNTRUSTED"
    with closing(db.execute("SELECT 1 FROM main.replay WHERE replay_key=?", (key,))) as cursor:
        if cursor.fetchone() is not None:
            return "DUPLICATE"
    pending = "state IN ('RESERVED','RECOVERY')"
    with closing(db.execute("SELECT COUNT(*) FROM main.replay WHERE " + pending)) as cursor:
        if cursor.fetchone()[0] >= GLOBAL_LIMIT:
            return "GLOBAL_LIMIT"
    with closing(db.execute(
        "SELECT COUNT(*) FROM main.replay WHERE peer=? AND " + pending, (peer,)
    )) as cursor:
        if cursor.fetchone()[0] >= PEER_LIMIT:
            return "PEER_LIMIT"
    with closing(db.execute(
        "INSERT INTO main.replay VALUES (?,?,?,?,?,?,'RESERVED')",
        (key, int(context.role), context.local_identity, peer, context.handshake_id, revision),
    )) as cursor:
        if cursor.rowcount != 1:
            raise RuntimeError("Expected one new replay record")
    return "RESERVED"


class DurableStore:

    def __init__(self, path, mode="WAL"):
        if mode not in ("DELETE", "WAL"):
            raise ValueError("Invalid journal mode")

        self.path = str(path)
        self.mode = mode

        db = self.connect()

        try:
            actual = db.execute(
                f"PRAGMA journal_mode={mode}"
            ).fetchone()[0]

            if actual.upper() != mode:
                raise RuntimeError("Journal mode mismatch")

            db.executescript(SCHEMA)

        finally:
            db.close()

    def connect(self):
        db = sqlite3.connect(
            self.path,
            isolation_level=None,
            timeout=5
        )

        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")

        return db

    @contextmanager
    def writer(self):
        db = self.connect()

        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")

        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise

        finally:
            db.close()

    def enroll(self, peer):
        require_bytes(peer, 1984, "peer")

        with self.writer() as db:
            changed = db.execute(
                ENROLL_PEER,
                (peer,)
            ).rowcount

            return changed == 1

    def trust_snapshot(self, peer):
        require_bytes(peer, 1984, "peer")

        db = self.connect()

        try:
            return db.execute(
                TRUST_SNAPSHOT,
                (peer,)
            ).fetchone()

        finally:
            db.close()

    def revoke(self, peer):
        return self._update_trust(peer, restore=False)

    def retrust(self, peer):
        return self._update_trust(peer, restore=True)

    def _update_trust(self, peer, *, restore):
        require_bytes(peer, 1984, "peer")
        with self.writer() as db:
            cursor = db.execute(TRUST_SNAPSHOT, (peer,))
            try:
                row = cursor.fetchone()
            finally:
                cursor.close()
            return update_trust(db, peer, row, restore=restore, max_revision=MAX_REVISION)

    def reserve(self, context, revision):
        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        require_revision(revision)

        with self.writer() as db:
            return reserve_in_transaction(db, context, revision)

    def replay_state(self, context):
        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        db = self.connect()

        try:
            row = db.execute(
                """SELECT state FROM replay
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            return None if row is None else row[0]

        finally:
            db.close()

    def pending_count(self):
        db = self.connect()

        try:
            return db.execute(
                """SELECT COUNT(*) FROM replay
                   WHERE state IN
                   ('RESERVED','RECOVERY')"""
            ).fetchone()[0]

        finally:
            db.close()

    def integrity(self):
        db = self.connect()

        try:
            return (
                db.execute(
                    "PRAGMA integrity_check"
                ).fetchall() == [("ok",)]

                and db.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall() == []
            )

        finally:
            db.close()
