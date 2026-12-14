"""Synchronous initiator coordinator research model.

No network publication.
No production authentication approval.
"""

import secrets
import time

from threading import Lock

from integrated_v1 import (
    ContextIdentity,
    Role,
    MAX_REVISION,
    require_bytes,
    require_integer,
)
from integrated_v1 import ProtocolState, HANDSHAKE_TIMEOUT_MS
from integrated_worker_cleanup_v1 import AbortBinding

from integrated_crypto_v1 import CryptoAdapter
from integrated_m3_v1 import M3Candidate, build_m3
from integrated_initiator_admission_v1 import (
    InitiatorAdmissionStore,
    authenticate_m2,
)
from integrated_retirement_v1 import RetirementRegistry
from integrated_worker_cleanup_v1 import cancel_for_abort
from integrated_worker_cleanup_v1 import require_idle_binding
from integrated_worker_cleanup_v1 import require_running_binding
from integrated_admission_v1 import AdmissionStore
from integrated_m1_v1 import (
    build_m1,
    EphemeralCleanupError,
    EphemeralGenerationError,
)


def monotonic_ms():
    return time.monotonic_ns() // 1_000_000


class InitiatorCoordinator:

    def __init__(
        self,
        store,
        adapter,
        local_identity,
        identity_handle,
        clock=monotonic_ms,
    ):
        if not isinstance(store, AdmissionStore):
            raise ValueError("Invalid store")

        if not isinstance(adapter, CryptoAdapter):
            raise ValueError("Invalid adapter")

        require_bytes(
            local_identity, 1984, "local identity"
        )

        if not callable(clock):
            raise ValueError("Invalid clock")

        self._store = store
        self._adapter = adapter
        self._local_identity = local_identity
        self._identity_handle = identity_handle
        self._clock = clock
        self._registry = RetirementRegistry()
        self._candidates = {}
        self._m3_candidates = {}
        self._abort_bindings = {}
        self._installations = {}
        self._lock = Lock()
        self._blocked = False
        self._last_ms = 0
        self._quarantine = {}

    def _now(self):
        now = require_integer(
            self._clock(),
            self._last_ms,
            MAX_REVISION,
            "time"
        )

        self._last_ms = now

        return now

    def _current_revision(self, peer):
        row = self._store.trust_snapshot(peer)

        if row is None:
            return None

        revision, trusted, exhausted = row

        if trusted != 1 or exhausted != 0:
            return None

        return revision

    def start(self, peer):
        require_bytes(peer, 1984, "peer identity")

        if peer == self._local_identity:
            raise ValueError("Self handshake forbidden")

        with self._lock:
            if self._blocked:
                return "COORDINATOR_BLOCKED", None

            revision = self._current_revision(peer)

            if revision is None:
                return "UNTRUSTED", None

            context = ContextIdentity(
                Role.INITIATOR,
                self._local_identity,
                peer,
                secrets.token_bytes(32)
            )

            registered_at = self._now()
            expected_deadline = (
                registered_at + HANDSHAKE_TIMEOUT_MS
            )

            status, handle = self._registry.register(
                context, revision, registered_at
            )

            if status != "REGISTERED":
                return status, None

            abort_binding = AbortBinding(
                state=ProtocolState.IDLE,
                operation=0,
                revision=revision,
                deadline=expected_deadline,
            )

            reserved = False
            reservation_attempted = False
            ticket = None
            candidate = None
            success = False
            ownership_uncertain = False

            try:
                reservation_attempted = True

                status = self._store.reserve(
                    context, revision
                )

                if status != "RESERVED":
                    if status not in (
                        "UNTRUSTED",
                        "DUPLICATE",
                        "GLOBAL_LIMIT",
                        "PEER_LIMIT"
                    ):
                        raise RuntimeError(
                            "Unknown reservation outcome"
                        )

                    reservation_attempted = False
                    return status, None

                reserved = True

                ticket = self._registry.issue(
                    handle, self._now(), revision
                )

                if ticket is None:
                    return "TICKET_REJECTED", None

                abort_binding = AbortBinding(
                    state=ProtocolState.IDLE,
                    operation=1,
                    revision=revision,
                    deadline=expected_deadline,
                )

                require_running_binding(
                    self._registry,
                    handle,
                    ticket,
                    abort_binding,
                )

                candidate = build_m1(
                    self._adapter,
                    context,
                    self._identity_handle
                )

                current = self._current_revision(peer)

                if current != revision:
                    return "UNTRUSTED", None

                if not self._registry.complete(
                    handle,
                    ticket,
                    self._now(),
                    current
                ):
                    return "COMPLETION_REJECTED", None

                status = self._store.inspect_m1_publication(
                    context,
                    revision,
                    candidate.frame,
                    ticket.deadline_ms,
                    self._now
                )

                if status != "PREREQUISITES_MET":
                    return status, None

                current = self._current_revision(peer)

                if current != revision:
                    return "UNTRUSTED", None

                if self._registry.advance(
                    handle,
                    ticket,
                    self._now(),
                    current
                ) is not True:
                    return "TRANSITION_REJECTED", None

                abort_binding = AbortBinding(
                    state=ProtocolState.WAIT_M2,
                    operation=1,
                    revision=revision,
                    deadline=expected_deadline,
                )


                require_idle_binding(
                    self._registry,
                    handle,
                    abort_binding,
                    message="WAIT_M2 transition binding mismatch",
                )

                # Verified transition releases local ownership.
                ticket = None

                self._abort_bindings[
                    context.replay_key
                ] = abort_binding

                self._candidates[
                    context.replay_key
                ] = candidate

                success = True

                return "M1_STAGED", handle

            except EphemeralCleanupError as exc:
                ownership_uncertain = True
                self._blocked = True

                self._quarantine[
                    context.replay_key
                ] = exc.private_handle

                raise

            except EphemeralGenerationError:
                ownership_uncertain = True
                self._blocked = True

                self._quarantine[
                    context.replay_key
                ] = None

                raise

            finally:
                if not success and not ownership_uncertain:
                    try:
                        if candidate is not None:
                            self._quarantine[
                                context.replay_key
                            ] = candidate.ephemeral_handle

                        cancel_for_abort(
                            self._registry,
                            handle,
                            ticket,
                            revision,
                            binding=abort_binding,
                        )

                        self._candidates.pop(
                            context.replay_key, None
                        )

                        if candidate is not None:
                            self._adapter.destroy_ephemeral(
                                candidate.ephemeral_handle
                            )

                            del self._quarantine[
                                context.replay_key
                            ]

                        if reserved:
                            result = self._store.abort_reservation(
                                context, revision
                            )

                            if result not in (
                                "ABORTED",
                                "ALREADY_ABORTED"
                            ):
                                raise RuntimeError(
                                    "Durable abort unresolved"
                                )

                            retired = self._registry.retire_aborted(
                                handle, self._store
                            )

                        elif reservation_attempted:
                            raise RuntimeError(
                                "Reservation outcome uncertain"
                            )

                        else:
                            retired = self._registry._retire_unreserved(
                                handle
                            )

                        if retired != "RETIRED":
                            raise RuntimeError(
                                "Registry retirement unresolved"
                            )

                        self._abort_bindings.pop(
                            context.replay_key, None
                        )

                    except BaseException:
                        self._blocked = True
                        raise

    def receive_m2(self, handle, frame):
        """Authenticate M2 and stage M3.

        Synchronous research coordinator.
        No network publication or session activation.
        """

        from integrated_v1 import (
            ProtocolState,
            OperationState,
        )

        with self._lock:

            if self._blocked:
                return "COORDINATOR_BLOCKED"

            if not isinstance(
                self._store,
                InitiatorAdmissionStore,
            ):
                return "UNSUPPORTED_STORE"

            snapshot = self._registry.snapshot(handle)

            if snapshot is None:
                return "NOT_FOUND"

            state, operation, operation_id, stored_revision, stored_deadline = snapshot

            if (
                state is not ProtocolState.WAIT_M2
                or operation is not OperationState.IDLE
            ):
                return "INVALID_STATE"

            context = handle.context
            key = context.replay_key

            abort_binding = self._abort_bindings.get(key)

            if (
                type(abort_binding) is not AbortBinding
                or abort_binding.state is not ProtocolState.WAIT_M2
                or state is not abort_binding.state
                or operation_id != abort_binding.operation
                or stored_revision != abort_binding.revision
                or stored_deadline != abort_binding.deadline
            ):
                self._blocked = True

                raise RuntimeError(
                    "M2 caller binding mismatch"
                )

            revision = abort_binding.revision
            deadline = abort_binding.deadline

            original = self._candidates.get(key)

            if (
                original is None
                or original.context != context
                or original.ephemeral_handle is None
                or key in self._m3_candidates
                or key in self._quarantine
            ):
                self._blocked = True

                raise RuntimeError(
                    "M2 ownership unresolved"
                )

            ticket = None
            secret = None
            candidate = None
            keep_context = False
            destruction_uncertain = False
            private_destroyed = False

            def inspect_admission():
                return self._store.inspect_m2_admission(
                    context,
                    revision,
                    original.frame,
                    frame,
                    deadline,
                    self._now,
                )

            def destroy_original():

                nonlocal destruction_uncertain
                nonlocal private_destroyed

                destruction_uncertain = True

                self._quarantine[key] = (
                    original.ephemeral_handle
                )

                del self._candidates[key]

                self._adapter.destroy_ephemeral(
                    original.ephemeral_handle
                )

                private_destroyed = True

                del self._quarantine[key]

                destruction_uncertain = False

            try:

                if self._now() >= deadline:
                    return "EXPIRED"

                if self._current_revision(
                    context.peer_identity
                ) != revision:
                    return "UNTRUSTED"

                status, authenticated = authenticate_m2(
                    self._store,
                    self._adapter,
                    context,
                    revision,
                    original.frame,
                    frame,
                    deadline,
                    self._now,
                )

                if status in (
                    "INVALID_FRAME",
                    "AUTHENTICATION_FAILED",
                ):

                    gate = self._store.inspect_m1_publication(
                        context,
                        revision,
                        original.frame,
                        deadline,
                        self._now,
                    )

                    if gate != "PREREQUISITES_MET":
                        return gate

                    keep_context = True
                    return status

                if status != "AUTHENTICATED":
                    return status

                if (
                    authenticated is None
                    or authenticated.context != context
                    or authenticated.revision != revision
                    or authenticated.m1 != original.frame
                    or authenticated.frame != frame
                    or authenticated.deadline_ms != deadline
                ):
                    raise RuntimeError(
                        "Authenticated M2 binding mismatch"
                    )

                ticket = self._registry.issue(
                    handle,
                    self._now(),
                    revision,
                )

                if ticket is None:
                    return "TICKET_REJECTED"

                abort_binding = AbortBinding(
                    state=ProtocolState.WAIT_M2,
                    operation=abort_binding.operation + 1,
                    revision=revision,
                    deadline=deadline,
                )

                require_running_binding(
                    self._registry,
                    handle,
                    ticket,
                    abort_binding,
                )

                self._abort_bindings[key] = abort_binding

                if (
                    ticket.operation != abort_binding.operation
                    or ticket.revision != revision
                    or ticket.context != context
                    or ticket.generation != handle.generation
                    or ticket.expected_state
                    is not ProtocolState.WAIT_M2
                    or ticket.deadline_ms != deadline
                ):
                    raise RuntimeError(
                        "M2 ticket binding mismatch"
                    )

                gate = inspect_admission()

                if gate != "PREREQUISITES_MET":
                    return gate

                if self._current_revision(
                    context.peer_identity
                ) != revision:
                    return "UNTRUSTED"

                if self._now() >= deadline:
                    return "EXPIRED"

                secret = self._adapter.decapsulate(
                    original.ephemeral_handle,
                    authenticated.frame[76:1196],
                )

                require_bytes(
                    secret, 32, "shared secret"
                )

                gate = inspect_admission()

                if gate != "PREREQUISITES_MET":
                    return gate

                status, candidate = build_m3(
                    self._adapter,
                    context,
                    original.frame,
                    authenticated.frame,
                    secret,
                )

                secret = None

                current = self._current_revision(
                    context.peer_identity
                )

                if current != revision:
                    return "UNTRUSTED"

                if not self._registry.complete(
                    handle,
                    ticket,
                    self._now(),
                    current,
                ):
                    return "COMPLETION_REJECTED"

                if status == "INVALID_MACR":

                    if candidate is not None:
                        raise RuntimeError(
                            "Unexpected invalid MacR candidate"
                        )

                    gate = inspect_admission()

                    if gate != "PREREQUISITES_MET":
                        return gate

                    if self._registry.discard_ready(
                        handle, ticket
                    ) is not True:
                        raise RuntimeError(
                            "Candidate discard unresolved"
                        )

                    require_idle_binding(
                        self._registry,
                        handle,
                        abort_binding,
                        message="M2 retry binding mismatch",
                    )

                    # Verified transition releases local ownership.
                    ticket = None

                    keep_context = True

                    return "INVALID_MACR"

                if status != "M3_BUILT":
                    return status

                if (
                    type(candidate) is not M3Candidate
                    or candidate.context != context
                    or candidate.m1 != original.frame
                    or candidate.m2 != frame
                ):
                    raise RuntimeError(
                        "M3 candidate binding mismatch"
                    )

                gate = self._store.inspect_m3_staging(
                    context,
                    revision,
                    candidate.m1,
                    candidate.m2,
                    candidate.frame,
                    deadline,
                    self._now,
                )

                if gate != "PREREQUISITES_MET":
                    return gate

                expected = (
                    abort_binding.state,
                    OperationState.READY,
                    abort_binding.operation,
                    revision,
                    deadline,
                )

                if self._registry.snapshot(handle) != expected:
                    raise RuntimeError(
                        "M2 pre-destruction binding mismatch"
                    )

                destroy_original()

                gate = self._store.inspect_m3_staging(
                    context,
                    revision,
                    candidate.m1,
                    candidate.m2,
                    candidate.frame,
                    deadline,
                    self._now,
                )

                if gate != "PREREQUISITES_MET":
                    return gate

                current = self._current_revision(
                    context.peer_identity
                )

                if current != revision:
                    return "UNTRUSTED"

                if self._registry.advance(
                    handle,
                    ticket,
                    self._now(),
                    current,
                ) is not True:
                    return "TRANSITION_REJECTED"

                abort_binding = AbortBinding(
                    state=ProtocolState.WAIT_M4,
                    operation=abort_binding.operation,
                    revision=revision,
                    deadline=deadline,
                )


                require_idle_binding(
                    self._registry,
                    handle,
                    abort_binding,
                    message="M2 transition binding mismatch",
                )

                # Verified transition releases local ownership.
                ticket = None

                self._abort_bindings[key] = abort_binding

                self._registry._pin_candidate(handle, candidate)
                self._m3_candidates[key] = candidate

                keep_context = True

                return "M3_STAGED"

            finally:

                secret = None

                if not keep_context:

                    candidate = None

                    try:

                        self._m3_candidates.pop(
                            key, None
                        )

                        if destruction_uncertain:
                            self._blocked = True

                        else:

                            cancel_for_abort(
                                self._registry,
                                handle,
                                ticket,
                                revision,
                                binding=abort_binding,
                            )

                            if not private_destroyed:
                                destroy_original()

                            result = self._store.abort_reservation(
                                context, revision
                            )

                            if result not in (
                                "ABORTED",
                                "ALREADY_ABORTED",
                            ):
                                raise RuntimeError(
                                    "Durable abort unresolved"
                                )

                            retired = self._registry.retire_aborted(
                                handle,
                                self._store,
                            )

                            if retired != "RETIRED":
                                raise RuntimeError(
                                    "Registry retirement unresolved"
                                )

                            del self._abort_bindings[key]

                    except BaseException:

                        self._blocked = True

                        raise

    def snapshot(self, handle):
        with self._lock:
            return self._registry.snapshot(handle)

    def staged_count(self):
        with self._lock:
            return (
                len(self._candidates)
                + len(self._m3_candidates)
            )

    def m3_staged_count(self):
        with self._lock:
            return len(self._m3_candidates)

    def receive_m4(self, handle, frame):
        """Verify M4 and complete a managed research installation."""
        from integrated_coordinator_finish_v1 import finish
        with self._lock:
            return finish(self, handle, Role.INITIATOR, frame)

    def recover(self, handle):
        """Reconcile a live coordinator's interrupted installation under its lock."""
        from integrated_coordinator_finish_v1 import recover
        from integrated_v1 import Role
        with self._lock:
            return recover(self, handle, Role.INITIATOR)

    def recovery_binding(self, handle):
        """Return the non-secret binding retained for an unresolved installation."""
        with self._lock:
            if self._registry.snapshot(handle) is None:
                return None
            return self._installations.get(handle.context.replay_key)

    def cancel_staged(self, handle):
        """Cancel an idle WAIT_M2 or WAIT_M4 context.

        Synchronous research coordinator only.
        Running worker cancellation is not supported.
        """

        from integrated_v1 import (
            ProtocolState,
            OperationState,
        )

        with self._lock:

            if self._blocked:
                return "COORDINATOR_BLOCKED"

            snapshot = self._registry.snapshot(
                handle
            )

            if snapshot is None:
                return "NOT_FOUND"

            state, operation, operation_id, stored_revision, stored_deadline = snapshot

            if (
                state not in (
                    ProtocolState.WAIT_M2,
                    ProtocolState.WAIT_M4,
                )
                or operation is not OperationState.IDLE
            ):
                return "INVALID_STATE"

            context = handle.context
            key = context.replay_key

            abort_binding = self._abort_bindings.get(key)

            if (
                type(abort_binding) is not AbortBinding
                or state is not abort_binding.state
                or operation_id != abort_binding.operation
                or stored_revision != abort_binding.revision
                or stored_deadline != abort_binding.deadline
            ):
                self._blocked = True

                raise RuntimeError(
                    "Staged caller binding mismatch"
                )

            revision = abort_binding.revision

            candidate = self._candidates.get(key)
            m3_candidate = self._m3_candidates.get(key)

            if state is ProtocolState.WAIT_M2:

                valid = (
                    candidate is not None
                    and candidate.context == context
                    and candidate.ephemeral_handle is not None
                    and m3_candidate is None
                    and key not in self._quarantine
                )

            else:

                valid = (
                    candidate is None
                    and type(m3_candidate) is M3Candidate
                    and m3_candidate.context == context
                    and key not in self._quarantine
                )

            if not valid:
                self._blocked = True

                raise RuntimeError(
                    "Staged handshake ownership unresolved"
                )

            try:

                cancel_for_abort(
                    self._registry,
                    handle,
                    None,
                    revision,
                    binding=abort_binding,
                )

                if state is ProtocolState.WAIT_M2:

                    self._quarantine[key] = (
                        candidate.ephemeral_handle
                    )

                    del self._candidates[key]

                    self._adapter.destroy_ephemeral(
                        candidate.ephemeral_handle
                    )

                    del self._quarantine[key]

                    candidate = None

                else:

                    # WAIT_M4 owns no ephemeral handle.
                    # Drop logical ownership of M3 and keys.
                    # Python bytes cannot be reliably wiped.
                    del self._m3_candidates[key]

                    m3_candidate = None

                result = self._store.abort_reservation(
                    context,
                    revision,
                )

                if result not in (
                    "ABORTED",
                    "ALREADY_ABORTED",
                ):
                    raise RuntimeError(
                        "Durable abort unresolved"
                    )

                retired = self._registry.retire_aborted(
                    handle,
                    self._store,
                )

                if retired != "RETIRED":
                    raise RuntimeError(
                        "Registry retirement unresolved"
                    )

                del self._abort_bindings[key]

                return "ABORTED"

            except BaseException:

                self._blocked = True

                raise

    def registry_count(self):
        with self._lock:
            return self._registry.count()

    def quarantine_count(self):
        with self._lock:
            return len(self._quarantine)

    def pending_count(self):
        return self._store.pending_count()

    def blocked(self):
        with self._lock:
            return self._blocked
