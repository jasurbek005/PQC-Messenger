"""Unified durable handshake research store.

Host SQLite reference only.
Not an Android Room implementation.
Not approved for production use.
"""

import sqlite3

from contextlib import contextmanager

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
                """INSERT INTO trust
                   (peer,revision,trusted,exhausted)
                   VALUES (?,1,1,0)
                   ON CONFLICT(peer) DO NOTHING""",
                (peer,)
            ).rowcount

            return changed == 1

    def trust_snapshot(self, peer):
        require_bytes(peer, 1984, "peer")

        db = self.connect()

        try:
            return db.execute(
                """SELECT revision,trusted,exhausted
                   FROM trust WHERE peer=?""",
                (peer,)
            ).fetchone()

        finally:
            db.close()

    def revoke(self, peer):
        require_bytes(peer, 1984, "peer")

        with self.writer() as db:
            row = db.execute(
                """SELECT revision,trusted,exhausted
                   FROM trust WHERE peer=?""",
                (peer,)
            ).fetchone()

            if row is None:
                return False

            revision, trusted, exhausted = row

            if exhausted:
                return False

            if revision == MAX_REVISION:
                db.execute(
                    """UPDATE trust
                       SET trusted=0,exhausted=1
                       WHERE peer=?""",
                    (peer,)
                )

                return True

            if not trusted:
                return False

            db.execute(
                """UPDATE trust
                   SET revision=?,trusted=0
                   WHERE peer=?""",
                (revision + 1, peer)
            )

            return True

    def retrust(self, peer):
        require_bytes(peer, 1984, "peer")

        with self.writer() as db:
            row = db.execute(
                """SELECT revision,trusted,exhausted
                   FROM trust WHERE peer=?""",
                (peer,)
            ).fetchone()

            if row is None:
                return False

            revision, trusted, exhausted = row

            if trusted or exhausted:
                return False

            if revision == MAX_REVISION:
                db.execute(
                    """UPDATE trust
                       SET trusted=0,exhausted=1
                       WHERE peer=?""",
                    (peer,)
                )

                return False

            db.execute(
                """UPDATE trust
                   SET revision=?,trusted=1
                   WHERE peer=?""",
                (revision + 1, peer)
            )

            return True

    def reserve(self, context, revision):
        if type(context) is not ContextIdentity:
            raise ValueError("Invalid context")

        require_revision(revision)

        with self.writer() as db:
            trust = db.execute(
                """SELECT revision,trusted,exhausted
                   FROM trust WHERE peer=?""",
                (context.peer_identity,)
            ).fetchone()

            if trust != (revision, 1, 0):
                return "UNTRUSTED"

            duplicate = db.execute(
                """SELECT 1 FROM replay
                   WHERE replay_key=?""",
                (context.replay_key,)
            ).fetchone()

            if duplicate is not None:
                return "DUPLICATE"

            total = db.execute(
                """SELECT COUNT(*) FROM replay
                   WHERE state IN
                   ('RESERVED','RECOVERY')"""
            ).fetchone()[0]

            if total >= GLOBAL_LIMIT:
                return "GLOBAL_LIMIT"

            peer_count = db.execute(
                """SELECT COUNT(*) FROM replay
                   WHERE peer=? AND state IN
                   ('RESERVED','RECOVERY')""",
                (context.peer_identity,)
            ).fetchone()[0]

            if peer_count >= PEER_LIMIT:
                return "PEER_LIMIT"

            db.execute(
                """INSERT INTO replay VALUES
                   (?,?,?,?,?,?,'RESERVED')""",
                (
                    context.replay_key,
                    int(context.role),
                    context.local_identity,
                    context.peer_identity,
                    context.handshake_id,
                    revision,
                )
            )

            return "RESERVED"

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
