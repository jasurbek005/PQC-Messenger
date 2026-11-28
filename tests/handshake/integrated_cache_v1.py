"""Integrated completion cache research model.

Host SQLite only.
Cache inspection is not publication authorization.
"""

import hashlib

from integrated_v1 import (
    Role,
    MAX_REVISION,
    require_integer,
)

from integrated_activation_v1 import (
    InstallationBinding,
)

from integrated_recovery_v1 import RecoveryStore


CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS completion_expiry (
    sid TEXT PRIMARY KEY
        REFERENCES session(sid),

    m3_digest BLOB NOT NULL
        CHECK(length(m3_digest)=32),

    m4_digest BLOB NOT NULL
        CHECK(length(m4_digest)=32),

    expires_ms INTEGER NOT NULL
        CHECK(expires_ms>=1),

    expired_at_ms INTEGER NOT NULL
        CHECK(expired_at_ms>=expires_ms)
) STRICT;
"""


class CacheStore(RecoveryStore):

    def __init__(self, path, mode="WAL"):
        super().__init__(path, mode)

        with self.writer() as db:
            db.execute(CACHE_SCHEMA)

    @staticmethod
    def expiry_row(db, binding):
        return db.execute(
            """SELECT m3_digest,m4_digest,
                      expires_ms,expired_at_ms
               FROM completion_expiry
               WHERE sid=?""",
            (binding.sid,)
        ).fetchone()

    def inspect_snapshot(
        self,
        db,
        binding,
        reported_durable=False
    ):
        marker = self.expiry_row(db, binding)

        if marker is None:
            return super().inspect_snapshot(
                db,
                binding,
                reported_durable
            )

        if binding.context.role is not Role.RESPONDER:
            return "CONFLICT"

        sessions, records = self.installation_records(
            db, binding
        )

        if records["completion"] is not None:
            return "CONFLICT"

        row = self.intent_row(db, binding)

        if not self.binding_matches(row, binding):
            return "CONFLICT"

        if row[6] != "COMMITTED":
            return "CONFLICT"

        if self.exact_replay_row(
            db, binding
        ) != "CONSUMED":
            return "CONFLICT"

        expected = (
            binding.sid,
            binding.replay_key,
            binding.context.peer_identity,
            binding.revision,
            int(binding.context.role),
            binding.th5
        )

        if len(sessions) != 1:
            return "PARTIAL"

        session = sessions[0]

        if session[:6] != expected:
            return "CONFLICT"

        wrapped = records["wrapped_keys"]
        outgoing = records["outgoing"]
        incoming = records["incoming"]

        if any(
            item is None
            for item in (wrapped, outgoing, incoming)
        ):
            return "PARTIAL"

        if (
            type(wrapped[1]) is not bytes
            or len(wrapped[1]) != 94
        ):
            return "CORRUPT"

        if (
            type(outgoing[1]) is not int
            or not 0 <= outgoing[1] <= MAX_REVISION
        ):
            return "CORRUPT"

        if incoming[1] is not None:
            if (
                type(incoming[1]) is not int
                or not 0 <= incoming[1] <= MAX_REVISION
            ):
                return "CORRUPT"

        for digest in marker[:2]:
            if (
                type(digest) is not bytes
                or len(digest) != 32
            ):
                return "CORRUPT"

        if (
            type(marker[2]) is not int
            or type(marker[3]) is not int
            or not 1 <= marker[2] <= marker[3]
        ):
            return "CORRUPT"

        if session[6] != "ACTIVE":
            return "POLICY_BLOCKED"

        if not self.current_trust(db, binding):
            return "POLICY_BLOCKED"

        return "COMPLETE"

    def cache_status(self, binding, now_ms):
        """Diagnostic status only. Never returns M4."""

        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        require_integer(
            now_ms, 0, MAX_REVISION, "time"
        )

        db = self.connect()

        try:
            db.execute("BEGIN")

            result = self.inspect_snapshot(
                db, binding
            )

            if result != "COMPLETE":
                status = "BLOCKED"

            elif binding.context.role is Role.INITIATOR:
                status = "NOT_APPLICABLE"

            elif self.expiry_row(
                db, binding
            ) is not None:
                status = "EXPIRED"

            else:
                row = db.execute(
                    """SELECT expires_ms
                       FROM completion
                       WHERE sid=?""",
                    (binding.sid,)
                ).fetchone()

                if row is None:
                    status = "BLOCKED"

                elif now_ms >= row[0]:
                    status = "EXPIRED"

                else:
                    status = "AVAILABLE"

            db.execute("COMMIT")

            return status

        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise

        finally:
            db.close()

    def expire_completion(
        self,
        binding,
        now_ms,
        checkpoint=None
    ):
        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        require_integer(
            now_ms, 0, MAX_REVISION, "time"
        )

        if binding.context.role is not Role.RESPONDER:
            return "NOT_APPLICABLE"

        with self.writer() as db:

            result = self.inspect_snapshot(
                db, binding
            )

            if result != "COMPLETE":
                return "BLOCKED"

            if self.expiry_row(
                db, binding
            ) is not None:
                return "ALREADY_EXPIRED"

            row = db.execute(
                """SELECT m3,m4,expires_ms
                   FROM completion WHERE sid=?""",
                (binding.sid,)
            ).fetchone()

            if row is None:
                return "BLOCKED"

            m3, m4, expires_ms = row

            if now_ms < expires_ms:
                return "NOT_EXPIRED"

            db.execute(
                """INSERT INTO completion_expiry
                   VALUES (?,?,?,?,?)""",
                (
                    binding.sid,
                    hashlib.sha256(m3).digest(),
                    hashlib.sha256(m4).digest(),
                    expires_ms,
                    now_ms
                )
            )

            if checkpoint is not None:
                checkpoint("EXPIRY_MARKER")

            changed = db.execute(
                """DELETE FROM completion
                   WHERE sid=?""",
                (binding.sid,)
            ).rowcount

            if changed != 1:
                raise RuntimeError(
                    "Completion removal failed"
                )

            if checkpoint is not None:
                checkpoint("CACHE_REMOVED")

            return "EXPIRED"

    def cache_count(self):
        db = self.connect()

        try:
            return db.execute(
                "SELECT COUNT(*) FROM completion"
            ).fetchone()[0]

        finally:
            db.close()
