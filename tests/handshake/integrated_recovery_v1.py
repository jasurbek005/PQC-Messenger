"""Integrated recovery research model.

Host SQLite only.
No production publication authorization.
"""

from integrated_v1 import (
    Role,
    MAX_REVISION,
)

from integrated_activation_v1 import (
    ActivationStore,
    InstallationBinding,
)

from integrated_crypto_v1 import checked_frame


class RecoveryStore(ActivationStore):

    @staticmethod
    def exact_replay_row(db, binding):
        row = db.execute(
            """SELECT role,local_identity,peer,
                      handshake_id,revision,state
               FROM replay WHERE replay_key=?""",
            (binding.replay_key,)
        ).fetchone()

        context = binding.context

        expected = (
            int(context.role),
            context.local_identity,
            context.peer_identity,
            context.handshake_id,
            binding.revision
        )

        if row is None or row[:5] != expected:
            return None

        return row[5]

    def fence_recovery(self, binding):
        """Invalidate a pending installation writer.

        Database writer serialization ensures that
        installation and invalidation cannot overlap
        at their transaction linearization points.
        """

        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        with self.writer() as db:
            row = self.intent_row(db, binding)

            if not self.binding_matches(row, binding):
                return "CONFLICT"

            replay = self.exact_replay_row(
                db, binding
            )

            if row[6] == "COMMITTED":
                if replay == "CONSUMED":
                    return "ALREADY_COMMITTED"

                return "CONFLICT"

            if row[6] == "ABORTED":
                if replay == "ABORTED":
                    return "ALREADY_ABORTED"

                return "CONFLICT"

            if row[6] != "PENDING":
                return "CONFLICT"

            if replay == "RECOVERY":
                return "ALREADY_FENCED"

            if replay != "RESERVED":
                return "CONFLICT"

            old_fence = row[5]

            new_fence = min(
                old_fence + 1,
                MAX_REVISION
            )

            changed = db.execute(
                """UPDATE intent SET fence=?
                   WHERE replay_key=?
                   AND fence=?
                   AND state='PENDING'""",
                (
                    new_fence,
                    binding.replay_key,
                    old_fence
                )
            ).rowcount

            if changed != 1:
                raise RuntimeError("Fence CAS failed")

            changed = db.execute(
                """UPDATE replay
                   SET state='RECOVERY'
                   WHERE replay_key=?
                   AND state='RESERVED'""",
                (binding.replay_key,)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Recovery CAS failed")

            return "FENCED"

    @staticmethod
    def installation_records(db, binding):

        session = db.execute(
            """SELECT sid,replay_key,peer,
                      revision,role,th5,state
               FROM session
               WHERE sid=? OR replay_key=?""",
            (binding.sid, binding.replay_key)
        ).fetchall()

        records = {}

        for table in (
            "wrapped_keys",
            "outgoing",
            "incoming",
            "completion"
        ):
            records[table] = db.execute(
                f"SELECT * FROM {table} WHERE sid=?",
                (binding.sid,)
            ).fetchone()

        return session, records

    def inspect_snapshot(
        self,
        db,
        binding,
        reported_durable=False
    ):
        row = self.intent_row(db, binding)

        if not self.binding_matches(row, binding):
            return "CONFLICT"

        replay = self.exact_replay_row(
            db, binding
        )

        if replay is None:
            return "CONFLICT"

        sessions, records = self.installation_records(
            db, binding
        )

        return self.classify_snapshot(
            binding, reported_durable, row, replay, sessions, records,
            self.current_trust(db, binding)
        )

    @staticmethod
    def classify_snapshot(binding, reported_durable, row, replay, sessions, records, trusted):
        """Classify an exact intent and replay pair with records from the same snapshot."""
        absent = (
            not sessions
            and all(
                value is None
                for value in records.values()
            )
        )

        if absent:
            if reported_durable:
                return "CONFLICT"

            if (
                row[6] == "ABORTED"
                and replay == "ABORTED"
            ):
                return "ABORTED"

            if row[6] != "PENDING":
                return "CONFLICT"

            if replay == "RESERVED":
                return "WRITER_UNFENCED"

            if replay == "RECOVERY":
                return "ABSENT"

            return "CONFLICT"

        if row[6] != "COMMITTED":
            return "PARTIAL"

        if replay != "CONSUMED":
            return "CONFLICT"

        if len(sessions) != 1:
            return "CONFLICT"

        expected = (
            binding.sid,
            binding.replay_key,
            binding.context.peer_identity,
            binding.revision,
            int(binding.context.role),
            binding.th5
        )

        session = sessions[0]

        if session[:6] != expected:
            return "CONFLICT"

        wrapped = records["wrapped_keys"]
        outgoing = records["outgoing"]
        incoming = records["incoming"]
        completion = records["completion"]

        if any(
            value is None
            for value in (
                wrapped,
                outgoing,
                incoming
            )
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

        if binding.context.role is Role.RESPONDER:

            if completion is None:
                return "PARTIAL"

            try:
                checked_frame(
                    completion[1],
                    3,
                    binding.context.handshake_id
                )

                checked_frame(
                    completion[2],
                    4,
                    binding.context.handshake_id
                )

            except ValueError:
                return "CORRUPT"

            if (
                type(completion[3]) is not int
                or completion[3] < 1
            ):
                return "CORRUPT"

        elif completion is not None:
            return "CONFLICT"

        if session[6] != "ACTIVE":
            return "POLICY_BLOCKED"

        if not trusted:
            return "POLICY_BLOCKED"

        return "COMPLETE"

    def reconcile(
        self,
        binding,
        reported_durable=False
    ):
        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        db = self.connect()

        try:
            db.execute("BEGIN")

            result = self.inspect_snapshot(
                db,
                binding,
                reported_durable
            )

            db.execute("COMMIT")

            return result

        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise

        finally:
            db.close()

    def finalize_abort(
        self,
        binding,
        reported_durable=False
    ):
        if type(binding) is not InstallationBinding:
            raise ValueError("Invalid binding")

        with self.writer() as db:

            result = self.inspect_snapshot(
                db,
                binding,
                reported_durable
            )

            if result == "ABORTED":
                return "ALREADY_ABORTED"

            if result != "ABSENT":
                return "BLOCKED"

            changed = db.execute(
                """UPDATE intent
                   SET state='ABORTED'
                   WHERE replay_key=?
                   AND state='PENDING'""",
                (binding.replay_key,)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Intent abort CAS")

            changed = db.execute(
                """UPDATE replay
                   SET state='ABORTED'
                   WHERE replay_key=?
                   AND state='RECOVERY'""",
                (binding.replay_key,)
            ).rowcount

            if changed != 1:
                raise RuntimeError("Replay abort CAS")

            return "ABORTED"
