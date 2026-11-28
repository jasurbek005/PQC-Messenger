"""Integrated durable activation research model.

Host SQLite only.
No production authentication or key wrapping.
"""

from dataclasses import dataclass

from integrated_v1 import (
    ContextIdentity,
    MAX_REVISION,
    require_bytes,
    require_integer,
    require_revision,
)

from integrated_store_v1 import DurableStore
from reference_v1 import session_id


ACTIVATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS intent (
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
) STRICT;

CREATE TABLE IF NOT EXISTS session (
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
) STRICT;

CREATE TABLE IF NOT EXISTS wrapped_keys (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    blob BLOB NOT NULL
        CHECK(length(blob)=94)
) STRICT;

CREATE TABLE IF NOT EXISTS outgoing (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    next_counter INTEGER NOT NULL
        CHECK(next_counter>=0)
) STRICT;

CREATE TABLE IF NOT EXISTS incoming (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    last_counter INTEGER
        CHECK(last_counter>=0)
) STRICT;

CREATE TABLE IF NOT EXISTS completion (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    m3 BLOB NOT NULL
        CHECK(length(m3)=76),

    m4 BLOB NOT NULL
        CHECK(length(m4)=76),

    expires_ms INTEGER NOT NULL
        CHECK(expires_ms>=1)
) STRICT;

CREATE INDEX IF NOT EXISTS session_peer_state
ON session(peer,state);
"""


@dataclass(frozen=True)
class InstallationBinding:
    context: ContextIdentity
    installation_id: bytes
    th5: bytes
    generation: int
    revision: int

    def __post_init__(self):
        if type(self.context) is not ContextIdentity:
            raise ValueError("Invalid context")

        require_bytes(
            self.installation_id,
            32,
            "installation ID"
        )

        require_bytes(self.th5, 64, "TH5")

        require_integer(
            self.generation,
            1,
            MAX_REVISION,
            "generation"
        )

        require_revision(self.revision)

    @property
    def sid(self):
        return session_id(self.th5)

    @property
    def replay_key(self):
        return self.context.replay_key


class ActivationStore(DurableStore):

    def __init__(self, path, mode="WAL"):
        super().__init__(path, mode)

        db = self.connect()

        try:
            db.executescript(
                "BEGIN IMMEDIATE;\n"
                + ACTIVATION_SCHEMA
                + "\nCOMMIT;"
            )

        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise

        finally:
            db.close()

    @staticmethod
    def current_trust(db, binding):
        row = db.execute(
            """SELECT revision,trusted,exhausted
               FROM trust WHERE peer=?""",
            (binding.context.peer_identity,)
        ).fetchone()

        return row == (
            binding.revision, 1, 0
        )

    @staticmethod
    def exact_reservation(db, binding):
        row = db.execute(
            """SELECT role,local_identity,peer,
                      handshake_id,revision,state
               FROM replay WHERE replay_key=?""",
            (binding.replay_key,)
        ).fetchone()

        context = binding.context

        return row == (
            int(context.role),
            context.local_identity,
            context.peer_identity,
            context.handshake_id,
            binding.revision,
            "RESERVED"
        )

    @staticmethod
    def intent_row(db, binding):
        return db.execute(
            """SELECT installation_id,sid,th5,
                      generation,revision,fence,state
               FROM intent WHERE replay_key=?""",
            (binding.replay_key,)
        ).fetchone()

    @staticmethod
    def binding_matches(row, binding):
        if row is None:
            return False

        return row[:5] == (
            binding.installation_id,
            binding.sid,
            binding.th5,
            binding.generation,
            binding.revision
        )

    def prepare_intent(self, binding):
        """Internal research persistence operation.

        Does not itself establish authentication.
        Must later be gated by the coordinator.
        """

        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        with self.writer() as db:

            if not self.current_trust(db, binding):
                return "UNTRUSTED"

            if not self.exact_reservation(db, binding):
                return "INVALID_RESERVATION"

            existing = self.intent_row(db, binding)

            if existing is not None:
                if (
                    self.binding_matches(
                        existing, binding
                    )
                    and existing[6] == "PENDING"
                ):
                    return "ALREADY_PREPARED"

                return "CONFLICT"

            conflict = db.execute(
                """SELECT 1 FROM intent
                   WHERE installation_id=? OR sid=?""",
                (
                    binding.installation_id,
                    binding.sid
                )
            ).fetchone()

            if conflict is not None:
                return "CONFLICT"

            db.execute(
                """INSERT INTO intent VALUES
                   (?,?,?,?,?,?,0,'PENDING')""",
                (
                    binding.replay_key,
                    binding.installation_id,
                    binding.sid,
                    binding.th5,
                    binding.generation,
                    binding.revision
                )
            )

            return "PREPARED"

    def read_intent(self, binding):
        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        db = self.connect()

        try:
            return self.intent_row(db, binding)
        finally:
            db.close()

    def acquire_fence(self, binding):
        """Allocate the first durable writer fence.

        Reacquisition is prohibited until a separate
        recovery procedure has resolved ownership.
        """

        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        with self.writer() as db:

            if not self.current_trust(db, binding):
                return None

            if not self.exact_reservation(db, binding):
                return None

            row = self.intent_row(db, binding)

            if not self.binding_matches(row, binding):
                return None

            if row[6] != "PENDING":
                return None

            if row[5] != 0:
                return None

            changed = db.execute(
                """UPDATE intent SET fence=1
                   WHERE replay_key=?
                   AND fence=0
                   AND state='PENDING'""",
                (binding.replay_key,)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Fence CAS failed")

            return 1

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

            if revision == MAX_REVISION:
                db.execute(
                    """UPDATE trust
                       SET trusted=0,exhausted=1
                       WHERE peer=?""",
                    (peer,)
                )

            elif trusted and not exhausted:
                db.execute(
                    """UPDATE trust
                       SET revision=?,trusted=0
                       WHERE peer=?""",
                    (revision + 1, peer)
                )

            db.execute(
                """UPDATE session SET state='REVOKED'
                   WHERE peer=? AND state='ACTIVE'""",
                (peer,)
            )

            return bool(trusted or (
                revision == MAX_REVISION
                and not exhausted
            ))

    def install(
        self,
        binding,
        fence,
        wrapped,
        now_ms,
        deadline_ms,
        m3=None,
        m4=None,
        checkpoint=None
    ):
        """Internal atomic research installation.

        Wrapped key records are synthetic.
        Caller authentication is not implemented here.
        Successful return requires later reconciliation.
        """

        from integrated_v1 import (
            Role,
            CACHE_LIMIT,
            CACHE_TTL_MS,
        )

        from integrated_crypto_v1 import checked_frame

        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        require_integer(
            fence, 1, MAX_REVISION, "fence"
        )

        require_integer(
            now_ms, 0, MAX_REVISION, "time"
        )

        require_integer(
            deadline_ms, 1, MAX_REVISION, "deadline"
        )

        require_bytes(
            wrapped, 94, "synthetic wrapped record"
        )

        if now_ms >= deadline_ms:
            return "EXPIRED"

        context = binding.context
        responder = context.role is Role.RESPONDER

        if responder:
            checked_frame(
                m3, 3, context.handshake_id
            )

            checked_frame(
                m4, 4, context.handshake_id
            )

            if now_ms > MAX_REVISION - CACHE_TTL_MS:
                return "EXPIRED"

            expires_ms = now_ms + CACHE_TTL_MS

        elif m3 is not None or m4 is not None:
            raise ValueError(
                "Initiator completion cache forbidden"
            )

        def hit(name):
            if checkpoint is not None:
                checkpoint(name)

        with self.writer() as db:

            if not self.current_trust(db, binding):
                return "UNTRUSTED"

            row = self.intent_row(db, binding)

            if not self.binding_matches(row, binding):
                return "INVALID_INTENT"

            if row[6] != "PENDING":
                return "INVALID_INTENT_STATE"

            if row[5] != fence:
                return "STALE_FENCE"

            if not self.exact_reservation(db, binding):
                return "INVALID_RESERVATION"

            if responder:
                cache_count = db.execute(
                    "SELECT COUNT(*) FROM completion"
                ).fetchone()[0]

                if cache_count >= CACHE_LIMIT:
                    return "CACHE_LIMIT"

            hit("VALIDATED")

            db.execute(
                """INSERT INTO session VALUES
                   (?,?,?,?,?,?,'ACTIVE')""",
                (
                    binding.sid,
                    binding.replay_key,
                    context.peer_identity,
                    binding.revision,
                    int(context.role),
                    binding.th5,
                )
            )

            hit("SESSION")

            db.execute(
                "INSERT INTO wrapped_keys VALUES (?,?)",
                (binding.sid, wrapped)
            )

            hit("KEYS")

            db.execute(
                "INSERT INTO outgoing VALUES (?,0)",
                (binding.sid,)
            )

            hit("OUTGOING")

            db.execute(
                "INSERT INTO incoming VALUES (?,NULL)",
                (binding.sid,)
            )

            hit("INCOMING")

            if responder:
                db.execute(
                    """INSERT INTO completion
                       VALUES (?,?,?,?)""",
                    (
                        binding.sid,
                        m3,
                        m4,
                        expires_ms
                    )
                )

            hit("COMPLETION")

            changed = db.execute(
                """UPDATE replay
                   SET state='CONSUMED'
                   WHERE replay_key=?
                   AND state='RESERVED'""",
                (binding.replay_key,)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Replay CAS failed")

            hit("REPLAY")

            changed = db.execute(
                """UPDATE intent
                   SET state='COMMITTED'
                   WHERE replay_key=?
                   AND fence=?
                   AND state='PENDING'""",
                (binding.replay_key, fence)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Intent CAS failed")

            hit("INTENT")

        hit("AFTER_COMMIT")

        return "DURABLE"
