"""Linux research persistence only. Wrapped records are synthetic."""
from contextlib import closing

from integrated_activation_v1 import InstallationBinding
from integrated_crypto_v1 import checked_frame
from integrated_v1 import (
    CACHE_LIMIT, CACHE_TTL_MS, MAX_REVISION, ContextIdentity, Role,
    require_bytes, require_integer,
)


def validate_install(binding, fence, wrapped, now_ms, deadline_ms, m3, m4):
    if type(binding) is not InstallationBinding or type(binding.context) is not ContextIdentity:
        raise ValueError("Invalid installation binding")
    ctx = binding.context
    ctx = ContextIdentity(ctx.role, ctx.local_identity, ctx.peer_identity, ctx.handshake_id)
    item = InstallationBinding(ctx, binding.installation_id, binding.th5,
                               binding.generation, binding.revision)
    require_integer(fence, 1, MAX_REVISION, "fence")
    require_integer(now_ms, 0, MAX_REVISION, "time")
    require_integer(deadline_ms, 1, MAX_REVISION, "deadline")
    require_bytes(wrapped, 94, "synthetic wrapped record")
    if now_ms >= deadline_ms:
        return None
    completion = None
    if ctx.role is Role.RESPONDER:
        checked_frame(m3, 3, ctx.handshake_id)
        checked_frame(m4, 4, ctx.handshake_id)
        if now_ms > MAX_REVISION - CACHE_TTL_MS:
            return None
        completion = (m3, m4, now_ms + CACHE_TTL_MS)
    elif m3 is not None or m4 is not None:
        raise ValueError("Initiator completion cache forbidden")
    return item, fence, wrapped, completion


def install_in_transaction(db, item, fence, wrapped, completion):
    """Return a rejection or None for a staged install. Caller owns commit."""
    if not db.in_transaction:
        raise RuntimeError("Installation requires a write transaction")

    def one(sql, args=()):
        with closing(db.execute(sql, args)) as cur:
            return cur.fetchone()

    def write(sql, args):
        with closing(db.execute(sql, args)) as cur:
            if cur.rowcount != 1 or not db.in_transaction:
                raise RuntimeError("Session installation write failed")

    ctx = item.context
    sid, key, peer = item.sid, item.replay_key, ctx.peer_identity
    if one("SELECT revision,trusted,exhausted FROM main.trust WHERE peer=?",
           (peer,)) != (item.revision, 1, 0):
        return "UNTRUSTED"
    row = one("""SELECT installation_id,sid,th5,generation,revision,fence,state
                 FROM main.intent WHERE replay_key=?""", (key,))
    if row is None or row[:5] != (item.installation_id, sid, item.th5, item.generation, item.revision):
        return "INVALID_INTENT"
    if row[6] != "PENDING":
        return "INVALID_INTENT_STATE"
    if row[5] != fence:
        return "STALE_FENCE"
    if one("""SELECT role,local_identity,peer,handshake_id,revision,state
              FROM main.replay WHERE replay_key=?""", (key,)) != (
        int(ctx.role), ctx.local_identity, peer, ctx.handshake_id, item.revision, "RESERVED"
    ):
        return "INVALID_RESERVATION"
    if completion and one("SELECT COUNT(*) FROM main.completion")[0] >= CACHE_LIMIT:
        return "CACHE_LIMIT"

    write("INSERT INTO main.session VALUES (?,?,?,?,?,?,'ACTIVE')",
          (sid, key, peer, item.revision, int(ctx.role), item.th5))
    write("INSERT INTO main.wrapped_keys VALUES (?,?)", (sid, wrapped))
    write("INSERT INTO main.outgoing VALUES (?,0)", (sid,))
    write("INSERT INTO main.incoming VALUES (?,NULL)", (sid,))
    if completion:
        write("INSERT INTO main.completion VALUES (?,?,?,?)", (sid, *completion))
    write("UPDATE main.replay SET state='CONSUMED' WHERE replay_key=? AND state='RESERVED'",
          (key,))
    write("""UPDATE main.intent SET state='COMMITTED'
             WHERE replay_key=? AND fence=? AND state='PENDING'""", (key, fence))
    return None
