"""Synchronous research installation. Caller holds the coordinator lock."""
import secrets

from integrated_activation_v1 import InstallationBinding
from integrated_crypto_v1 import application_keys, checked_frame, verify_m4
from integrated_m3_v1 import M3Candidate
from integrated_m4_v1 import M4Candidate
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore
from integrated_v1 import OperationState, ProtocolState, Role, require_bytes
from integrated_worker_cleanup_v1 import AbortBinding
from reference_v1 import transcript


def finish(owner, handle, role, frame):
    if owner._blocked:
        return "COORDINATOR_BLOCKED"
    store = owner._store
    if type(store) is not ManagedCoordinatorStore or store._wrap_keys is None:
        return "INSTALLATION_UNAVAILABLE"
    snapshot = owner._registry.snapshot(handle)
    if snapshot is None:
        return "NOT_FOUND"
    state, status, operation, revision, deadline = snapshot
    if state is ProtocolState.RECOVERY_REQUIRED:
        return "RECOVERY_REQUIRED"
    initiator = role is Role.INITIATOR
    expected = ((ProtocolState.WAIT_M4, OperationState.IDLE) if initiator else
                (ProtocolState.WAIT_M3, OperationState.READY))
    if (state, status) != expected:
        return "INVALID_STATE"
    ctx = handle.context
    key = ctx.replay_key
    abort = owner._abort_bindings.get(key)
    if (ctx.role is not role or ctx.local_identity != owner._local_identity
            or type(abort) is not AbortBinding
            or abort != AbortBinding(state, operation, revision, deadline)
            or key in owner._candidates or key in owner._installations):
        raise RuntimeError("Installation ownership mismatch")
    frames = {}
    if initiator:
        staged = owner._m3_candidates
        candidate = staged.get(key)
        ticket = None
        if type(candidate) is not M3Candidate or key in owner._quarantine:
            raise RuntimeError("Invalid M3 ownership")
        try:
            checked_frame(frame, 4, ctx.handshake_id)
        except ValueError:
            return "INVALID_FRAME"
        third = candidate.frame
    else:
        staged = owner._m4_candidates
        ticket, candidate = staged[key]
        if type(candidate) is not M4Candidate or ticket is None:
            raise RuntimeError("Invalid M4 ownership")
        third, frame = candidate.m3, candidate.frame
        frames = dict(m3=third, m4=frame)
    now = owner._now()
    if now >= deadline:
        return "EXPIRED"
    owner._registry._check_candidate(handle, candidate, ticket, now)
    messages = (candidate.m1, candidate.m2, third, frame)
    if initiator:
        gate = store.inspect_m3_staging(ctx, revision, *messages[:3], deadline, owner._now)
    else:
        gate = store.inspect_m4_staging(ctx, revision, *messages, deadline, owner._now)
    if gate != "PREREQUISITES_MET":
        return gate
    if initiator:
        if not verify_m4(*messages, candidate.keys):
            return "INVALID_MACA"
        keys = application_keys(*messages, candidate.keys)
    else:
        keys = candidate.keys
        if keys.th5 != transcript(5, b"".join(messages)):
            raise RuntimeError("Staged transcript mismatch")
    item = InstallationBinding(ctx, secrets.token_bytes(32), keys.th5, handle.generation, revision)
    wrapped = store._wrap_keys(item, *keys.directional(role))
    require_bytes(wrapped, 94, "synthetic wrapped record")
    now = owner._now()
    if now >= deadline:
        return "EXPIRED"
    owner._registry._check_candidate(handle, candidate, ticket, now)
    reported = False
    owner._installations[key] = item
    try:
        result = store._prepare_writer(item)
        if result != "PREPARED":
            del owner._installations[key]
            return result
        now = owner._now()
        complete = False
        if now < deadline:
            owner._registry._check_candidate(handle, candidate, ticket, now, committing=True)
            del staged[key]
            del owner._abort_bindings[key]
            del candidate, keys
            result = store._install_once(item, wrapped, now, deadline, frames)
            reported = result == "DURABLE"
            complete = reported and store._inspect_installation(item, True) == "COMPLETE"
            complete = complete and owner._now() < deadline
        if complete:
            owner._registry._finish_installation(handle, complete=True)
            del owner._installations[key]
            store._activate_traffic(handle, item)
            return "ESTABLISHED"
    finally:
        if key in owner._installations:
            staged.pop(key, None)
            owner._abort_bindings.pop(key, None)
            owner._registry._finish_installation(
                handle, complete=False, recovery=(store, item, reported, operation, deadline)
            )
    return "RECOVERY_REQUIRED"


def recover(owner, handle, role):
    """Resolve only a retained local attempt. Never recreate a session or reset counters."""
    if owner._blocked:
        return "COORDINATOR_BLOCKED"
    registry = owner._registry
    snapshot = registry.snapshot(handle)
    if snapshot is None:
        return "NOT_FOUND"
    record = registry._recovery_record(handle)
    if record is None:
        return "INVALID_STATE"
    store, item, reported, operation, deadline = record
    ctx = handle.context
    key = ctx.replay_key
    staged = owner._m3_candidates if role is Role.INITIATOR else owner._m4_candidates
    if (type(store) is not ManagedCoordinatorStore or store is not owner._store
            or type(item) is not InstallationBinding or type(reported) is not bool
            or owner._installations.get(key) is not item or ctx.role is not role
            or item.context != ctx or ctx.local_identity != owner._local_identity
            or item.generation != handle.generation or key in owner._abort_bindings
            or key in owner._candidates or key in staged
            or snapshot[2:] != (operation, item.revision, deadline)):
        return "CONFLICT"
    result = store._recover_installation(item, reported)
    if result == "COMPLETE":
        if owner._now() >= deadline:
            return "EXPIRED"
        outcome = ProtocolState.ESTABLISHED
    elif result == "ABORTED" and not reported:
        outcome = ProtocolState.ABORTED
    else:
        return result
    registry._retire_recovered(handle, record, outcome)
    del owner._installations[key]
    if outcome is ProtocolState.ESTABLISHED:
        store._activate_traffic(handle, item)
    return outcome.value
