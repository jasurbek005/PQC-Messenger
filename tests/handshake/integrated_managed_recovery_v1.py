"""Explicit Linux research recovery. No automatic publication or key access."""
from contextlib import closing

from integrated_activation_v1 import ActivationStore, InstallationBinding
from integrated_recovery_v1 import RecoveryStore
from integrated_v1 import ContextIdentity, MAX_REVISION


def canonical_binding(item):
    if type(item) is not InstallationBinding or type(item.context) is not ContextIdentity:
        raise ValueError("Invalid installation binding")
    ctx = item.context
    return InstallationBinding(
        ContextIdentity(ctx.role, ctx.local_identity, ctx.peer_identity, ctx.handshake_id),
        item.installation_id, item.th5, item.generation, item.revision
    )


def recover_in_transaction(db, action, item, reported, *, protector=None):
    """Caller verifies the session schema and owns rollback and commit."""
    if not db.in_transaction or action not in ("inspect", "fence", "abort"):
        raise RuntimeError("Invalid recovery operation")

    def one(sql, params):
        with closing(db.execute(sql, params)) as cursor:
            return cursor.fetchone()

    def change(sql, params):
        with closing(db.execute(sql, params)) as cursor:
            if cursor.rowcount != 1 or not db.in_transaction:
                raise RuntimeError("Recovery transition failed")

    key = item.replay_key
    ctx = item.context
    intent = one("""SELECT installation_id,sid,th5,generation,revision,fence,state
                    FROM main.intent WHERE replay_key=?""", (key,))
    row = one("""SELECT role,local_identity,peer,handshake_id,revision,state
                 FROM main.replay WHERE replay_key=?""", (key,))
    if not ActivationStore.binding_matches(intent, item) or row is None or row[:5] != (
        int(ctx.role), ctx.local_identity, ctx.peer_identity, ctx.handshake_id, item.revision
    ):
        return "BLOCKED" if action == "abort" else "CONFLICT"

    replay = row[5]
    state = intent[6]
    fence = intent[5]
    if action == "fence":
        if (state, replay) == ("COMMITTED", "CONSUMED"):
            return "ALREADY_COMMITTED"
        if (state, replay) == ("ABORTED", "ABORTED"):
            return "ALREADY_ABORTED"
        if state != "PENDING":
            return "CONFLICT"
        if replay == "RECOVERY":
            return "ALREADY_FENCED"
        if replay != "RESERVED":
            return "CONFLICT"
        change("""UPDATE main.intent SET fence=?
                  WHERE replay_key=? AND fence=? AND state='PENDING'""",
               (min(fence + 1, MAX_REVISION), key, fence))
        change("""UPDATE main.replay SET state='RECOVERY'
                  WHERE replay_key=? AND state='RESERVED'""", (key,))
        return "FENCED"

    with closing(db.execute(
        """SELECT sid,replay_key,peer,revision,role,th5,state
           FROM main.session WHERE sid=? OR replay_key=?""", (item.sid, key)
    )) as cursor:
        sessions = cursor.fetchall()
    records = {
        table: one(f"SELECT * FROM main.{table} WHERE sid=?", (item.sid,))
        for table in ("wrapped_keys", "outgoing", "incoming", "completion")
    }
    trust = one("SELECT revision,trusted,exhausted FROM main.trust WHERE peer=?",
                (ctx.peer_identity,))
    result = RecoveryStore.classify_snapshot(
        item, reported, intent, replay, sessions, records, trust == (item.revision, 1, 0)
    )
    if result == "COMPLETE" and protector is not None:
        from integrated_key_protection_v1 import KeyProtectionError
        try:
            protector.unwrap(item, records["wrapped_keys"][1])
        except KeyProtectionError:
            return "CORRUPT"
    if action == "inspect":
        return result
    if result == "ABORTED":
        return "ALREADY_ABORTED"
    if result != "ABSENT":
        return "BLOCKED"
    change("""UPDATE main.intent SET state='ABORTED'
              WHERE replay_key=? AND fence=? AND state='PENDING'""", (key, fence))
    change("""UPDATE main.replay SET state='ABORTED'
              WHERE replay_key=? AND state='RECOVERY'""", (key,))
    return "ABORTED"
