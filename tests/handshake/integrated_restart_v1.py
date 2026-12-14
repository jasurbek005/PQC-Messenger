"""Explicit, bounded startup inspection for the host SQLite research model."""
from contextlib import closing

from integrated_activation_v1 import InstallationBinding
from integrated_managed_recovery_v1 import recover_in_transaction
from integrated_v1 import ContextIdentity, GLOBAL_LIMIT, IDENTITY_SIZE, Role, require_bytes


def validate_request(local, inspect, abort, reported):
    require_bytes(local, IDENTITY_SIZE, "local identity")
    for group in (inspect, abort, reported):
        if type(group) is not tuple or len(group) > GLOBAL_LIMIT:
            raise ValueError("Expected a bounded tuple of replay keys")
        for key in group:
            require_bytes(key, 32, "replay key")
    if set(abort).intersection(reported):
        raise ValueError("Cannot abort an installation reported durable")
    return local, frozenset(inspect), frozenset(abort), frozenset(reported)


def restart_in_transaction(db, local, inspect, abort, reported, protected, *, protector=None):
    """Do not publish sessions or return stored keys. Caller owns the transaction."""
    if not db.in_transaction:
        raise RuntimeError("Startup inspection requires an active transaction")
    with closing(db.execute(
        """SELECT replay_key FROM main.replay WHERE local_identity=?
           AND state IN ('RESERVED','RECOVERY') LIMIT ?""", (local, GLOBAL_LIMIT + 1)
    )) as cursor:
        pending = {row[0] for row in cursor}
    if len(pending) > GLOBAL_LIMIT:
        raise RuntimeError("Replay capacity exceeded")
    results = {}
    for key in sorted(pending | inspect | abort | reported):
        with closing(db.execute(
            """SELECT r.role,r.peer,r.handshake_id,r.revision,r.state,
                      i.installation_id,i.th5,i.generation,i.revision,
                      EXISTS(SELECT 1 FROM main.session s WHERE s.replay_key=r.replay_key)
               FROM main.replay r LEFT JOIN main.intent i ON i.replay_key=r.replay_key
               WHERE r.replay_key=? AND r.local_identity=?""", (key, local)
        )) as cursor:
            row = cursor.fetchone()
        if row is None:
            results[key] = "CONFLICT" if key in protected else "NOT_FOUND"
            continue
        role, peer, hid, revision, state, iid, th5, generation, intent_revision, session = row
        ctx = ContextIdentity(Role(role), local, peer, hid)
        if ctx.replay_key != key:
            results[key] = "CONFLICT"
            continue
        if iid is None:
            if session or key in protected or state not in ("RESERVED", "ABORTED"):
                results[key] = "CONFLICT"
            elif state == "ABORTED":
                results[key] = "ABORTED"
            elif key not in abort:
                results[key] = "PRE_INTENT"
            else:
                with closing(db.execute(
                    """UPDATE main.replay SET state='ABORTED'
                       WHERE replay_key=? AND local_identity=? AND revision=? AND state='RESERVED'
                         AND NOT EXISTS(SELECT 1 FROM main.intent WHERE replay_key=?)
                         AND NOT EXISTS(SELECT 1 FROM main.session WHERE replay_key=?)""",
                    (key, local, revision, key, key)
                )) as cursor:
                    if cursor.rowcount != 1:
                        raise RuntimeError("Pre-intent abort failed")
                results[key] = "ABORTED"
            continue
        if intent_revision != revision:
            results[key] = "CONFLICT"
            continue
        item = InstallationBinding(ctx, iid, th5, generation, revision)
        status = recover_in_transaction(db, "inspect", item, key in protected, protector=protector)
        if key in abort and status in ("WRITER_UNFENCED", "ABSENT"):
            if status == "WRITER_UNFENCED":
                if recover_in_transaction(db, "fence", item, False) != "FENCED":
                    raise RuntimeError("Startup fence failed")
            if recover_in_transaction(db, "abort", item, False) != "ABORTED":
                raise RuntimeError("Startup abort failed")
            status = recover_in_transaction(db, "inspect", item, False)
            if status != "ABORTED":
                raise RuntimeError("Startup verification failed")
        results[key] = status
    return results
