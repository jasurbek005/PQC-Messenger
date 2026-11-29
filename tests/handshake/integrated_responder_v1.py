"""Synchronous responder coordinator research model.

No network publication or installation authority.
Logical secret release is not physical zeroization.
Trusted synchronous provider and exclusive store ownership
are assumed by this research model.
"""

import time

from threading import Lock

from integrated_v1 import (
    MAX_REVISION,
    ProtocolState,
    OperationState,
    OperationTicket,
    require_bytes,
    require_integer,
)

from integrated_crypto_v1 import CryptoAdapter
from integrated_retirement_v1 import RetirementRegistry
from integrated_worker_cleanup_v1 import cancel_for_abort
from integrated_m2_v1 import M2Candidate, build_m2

from integrated_m4_v1 import M4Candidate, build_m4

from integrated_responder_m3_admission_v1 import (
    ResponderM3AdmissionStore,
)

from integrated_responder_admission_v1 import (
    authenticate_m1,
    ResponderAdmissionStore,
)


def monotonic_ms():
    return time.monotonic_ns() // 1_000_000


class ResponderCoordinator:

    def __init__(
        self,
        store,
        adapter,
        local_identity,
        identity_handle,
        clock=monotonic_ms,
    ):
        if not isinstance(store, ResponderAdmissionStore):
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
        self._m4_candidates = {}
        self._lock = Lock()
        self._blocked = False
        self._last_ms = 0

    def _now(self):
        now = require_integer(
            self._clock(),
            self._last_ms,
            MAX_REVISION,
            "time"
        )

        self._last_ms = now
        return now

    def _trusted(self, context, revision):
        return self._store.trust_snapshot(
            context.peer_identity
        ) == (revision, 1, 0)

    def _abort_owned(self, handle, revision):
        result = self._store.abort_reservation(
            handle.context, revision
        )

        if result not in (
            "ABORTED", "ALREADY_ABORTED"
        ):
            raise RuntimeError(
                "Durable abort unresolved"
            )

        result = self._registry.retire_aborted(
            handle, self._store
        )

        if result != "RETIRED":
            raise RuntimeError(
                "Registry retirement unresolved"
            )

    def receive_m1(self, frame):

        with self._lock:

            if self._blocked:
                return "COORDINATOR_BLOCKED", None

            status, admission = authenticate_m1(
                self._store,
                self._adapter,
                self._local_identity,
                frame,
                self._now
            )

            if status != "AUTHENTICATED":
                return status, None

            context = admission.context
            revision = admission.revision

            if self._now() >= admission.deadline_ms:
                return "EXPIRED", None

            status, handle = self._registry.register(
                context,
                revision,
                admission.received_ms
            )

            if status != "REGISTERED":
                return status, None

            reserved = False
            reservation_attempted = False
            success = False

            ticket = None
            candidate = None
            ciphertext = None
            shared_secret = None

            try:

                if self._now() >= admission.deadline_ms:
                    return "EXPIRED", None

                reservation_attempted = True

                status = self._store.reserve(
                    context, revision
                )

                if status != "RESERVED":

                    if status not in (
                        "UNTRUSTED",
                        "DUPLICATE",
                        "GLOBAL_LIMIT",
                        "PEER_LIMIT",
                    ):
                        raise RuntimeError(
                            "Unknown reservation outcome"
                        )

                    reservation_attempted = False
                    return status, None

                reserved = True

                if not self._trusted(
                    context, revision
                ):
                    return "UNTRUSTED", None

                ticket = self._registry.issue(
                    handle,
                    self._now(),
                    revision
                )

                if ticket is None:
                    return "TICKET_REJECTED", None

                if (
                    ticket.expected_state
                    is not ProtocolState.PRE_M2
                    or ticket.deadline_ms
                    != admission.deadline_ms
                ):
                    raise RuntimeError(
                        "Invalid PRE_M2 ticket"
                    )

                if not self._trusted(
                    context, revision
                ):
                    return "UNTRUSTED", None

                if self._now() >= ticket.deadline_ms:
                    return "EXPIRED", None

                ciphertext, shared_secret = (
                    self._adapter.encapsulate(
                        frame[4012:5228]
                    )
                )

                try:
                    if not self._trusted(
                        context, revision
                    ):
                        return "UNTRUSTED", None

                    if self._now() >= ticket.deadline_ms:
                        return "EXPIRED", None

                    candidate = build_m2(
                        self._adapter,
                        context,
                        self._identity_handle,
                        admission.frame,
                        ciphertext,
                        shared_secret
                    )

                finally:
                    shared_secret = None
                    ciphertext = None

                if not self._trusted(
                    context, revision
                ):
                    return "UNTRUSTED", None

                if not self._registry.complete(
                    handle,
                    ticket,
                    self._now(),
                    revision
                ):
                    return "COMPLETION_REJECTED", None

                status = self._store.inspect_m2_staging(
                    context,
                    revision,
                    candidate.m1,
                    candidate.frame,
                    ticket.deadline_ms,
                    self._now
                )

                if status != "PREREQUISITES_MET":
                    return status, None

                if not self._trusted(
                    context, revision
                ):
                    return "UNTRUSTED", None

                if not self._registry.advance(
                    handle,
                    ticket,
                    self._now(),
                    revision
                ):
                    return "TRANSITION_REJECTED", None

                self._candidates[
                    context.replay_key
                ] = candidate

                success = True

                return "M2_STAGED", handle

            finally:

                if not success:

                    shared_secret = None
                    ciphertext = None
                    candidate = None

                    try:

                        cancel_for_abort(
                            self._registry,
                            handle,
                            ticket,
                            revision,
                        )

                        if reserved:
                            self._abort_owned(
                                handle, revision
                            )

                        elif reservation_attempted:
                            raise RuntimeError(
                                "Reservation outcome uncertain"
                            )

                        else:
                            retired = (
                                self._registry._retire_unreserved(
                                    handle
                                )
                            )

                            if retired != "RETIRED":
                                raise RuntimeError(
                                    "Unreserved retirement unresolved"
                                )

                    except BaseException:
                        self._blocked = True
                        raise


    def receive_m3(self, handle, frame):
        """Authenticate M3 and stage an internal M4 candidate.

        WAIT_M3 / READY retains the exact operation ticket.
        No installation, activation or publication authority.
        """

        with self._lock:

            if self._blocked:
                return "COORDINATOR_BLOCKED"

            if not isinstance(
                self._store,
                ResponderM3AdmissionStore,
            ):
                return "UNSUPPORTED_STORE"

            snapshot = self._registry.snapshot(handle)

            if snapshot is None:
                return "NOT_FOUND"

            state, operation, _, revision, deadline = (
                snapshot
            )

            if (
                state is not ProtocolState.WAIT_M3
                or operation is not OperationState.IDLE
            ):
                return "INVALID_STATE"

            context = handle.context
            key = context.replay_key

            original = self._candidates.get(key)

            if (
                type(original) is not M2Candidate
                or original.context != context
                or key in self._m4_candidates
            ):
                self._blocked = True
                raise RuntimeError(
                    "Invalid M2 candidate ownership"
                )

            ticket = None
            candidate = None
            keep_context = False

            def inspect_admission():
                return self._store.inspect_m3_admission(
                    context,
                    revision,
                    original.m1,
                    original.frame,
                    frame,
                    deadline,
                    self._now,
                )

            def inspect_original():
                return self._store.inspect_m2_staging(
                    context,
                    revision,
                    original.m1,
                    original.frame,
                    deadline,
                    self._now,
                )

            try:

                if self._now() >= deadline:
                    return "EXPIRED"

                if not self._trusted(context, revision):
                    return "UNTRUSTED"

                result = inspect_admission()

                if result == "INVALID_FRAME":

                    result = inspect_original()

                    if result != "PREREQUISITES_MET":
                        return result

                    if not self._trusted(
                        context, revision
                    ):
                        return "UNTRUSTED"

                    if self._now() >= deadline:
                        return "EXPIRED"

                    keep_context = True
                    return "INVALID_FRAME"

                if result != "PREREQUISITES_MET":
                    return result

                ticket = self._registry.issue(
                    handle,
                    self._now(),
                    revision,
                )

                if ticket is None:
                    raise RuntimeError(
                        "M3 ticket issuance failed"
                    )

                if (
                    ticket.context != context
                    or ticket.generation != handle.generation
                    or ticket.expected_state
                    is not ProtocolState.WAIT_M3
                    or ticket.revision != revision
                    or ticket.deadline_ms != deadline
                ):
                    raise RuntimeError(
                        "M3 ticket binding mismatch"
                    )

                result = inspect_admission()

                if result != "PREREQUISITES_MET":
                    return result

                if not self._trusted(context, revision):
                    return "UNTRUSTED"

                if self._now() >= deadline:
                    return "EXPIRED"

                status, candidate = build_m4(
                    context,
                    original,
                    frame,
                )

                if not self._trusted(context, revision):
                    return "UNTRUSTED"

                now = self._now()

                if now >= deadline:
                    return "EXPIRED"

                if not self._registry.complete(
                    handle,
                    ticket,
                    now,
                    revision,
                ):
                    raise RuntimeError(
                        "M3 ticket completion rejected"
                    )

                if status == "INVALID_MACI":

                    if candidate is not None:
                        raise RuntimeError(
                            "Unexpected rejected candidate"
                        )

                    result = inspect_admission()

                    if result != "PREREQUISITES_MET":
                        return result

                    if not self._trusted(
                        context, revision
                    ):
                        return "UNTRUSTED"

                    if self._now() >= deadline:
                        return "EXPIRED"

                    if not self._registry.discard_ready(
                        handle,
                        ticket,
                    ):
                        raise RuntimeError(
                            "M3 retry ownership unresolved"
                        )

                    keep_context = True
                    return "INVALID_MACI"

                if status != "M4_BUILT":
                    raise RuntimeError(
                        "Unexpected M4 builder result"
                    )

                if (
                    type(candidate) is not M4Candidate
                    or candidate.context != context
                    or candidate.m1 != original.m1
                    or candidate.m2 != original.frame
                    or candidate.m3 != frame
                ):
                    raise RuntimeError(
                        "M4 candidate binding mismatch"
                    )

                result = self._store.inspect_m4_staging(
                    context,
                    revision,
                    candidate.m1,
                    candidate.m2,
                    candidate.m3,
                    candidate.frame,
                    deadline,
                    self._now,
                )

                if result != "PREREQUISITES_MET":
                    return result

                if not self._trusted(context, revision):
                    return "UNTRUSTED"

                if self._now() >= deadline:
                    return "EXPIRED"

                expected = (
                    ProtocolState.WAIT_M3,
                    OperationState.READY,
                    ticket.operation,
                    revision,
                    deadline,
                )

                if self._registry.snapshot(
                    handle
                ) != expected:
                    raise RuntimeError(
                        "M4 READY state mismatch"
                    )

                # Logical ownership transfer.
                # Retain the exact completed ticket.
                # Never advance directly to COMMITTING.

                self._m4_candidates[key] = (
                    ticket,
                    candidate,
                )

                del self._candidates[key]

                keep_context = True

                return "M4_STAGED"

            finally:

                if not keep_context:

                    candidate = None
                    original = None

                    try:

                        result = self._registry.cancel(
                            handle
                        )

                        if result == "WAIT_WORKER":

                            if ticket is None:
                                raise RuntimeError(
                                    "Missing worker ticket"
                                )

                            acknowledged = (
                                self._registry.worker_returned(
                                    handle,
                                    ticket,
                                )
                            )

                            if acknowledged is not True:
                                raise RuntimeError(
                                    "M3 worker return unresolved"
                                )

                            result = "ABORT_PENDING"

                        if result != "ABORT_PENDING":
                            raise RuntimeError(
                                "M3 cancellation unresolved"
                            )

                        current = self._registry.snapshot(
                            handle
                        )

                        if (
                            current is None
                            or current[0]
                            is not ProtocolState.WAIT_M3
                            or current[1]
                            is not OperationState.ABORT_PENDING
                            or current[3] != revision
                            or current[4] != deadline
                        ):
                            raise RuntimeError(
                                "M3 abort state mismatch"
                            )

                        self._candidates.pop(key, None)
                        self._m4_candidates.pop(key, None)

                        self._abort_owned(
                            handle,
                            revision,
                        )

                    except BaseException:
                        self._blocked = True
                        raise


    def cancel_staged(self, handle):
        """Cancel M2 or M4 staging before installation.

        Release logical ownership before durable retirement.
        No physical zeroization guarantee.
        """

        with self._lock:

            if self._blocked:
                return "COORDINATOR_BLOCKED"

            snapshot = self._registry.snapshot(handle)

            if snapshot is None:
                return "NOT_FOUND"

            state, operation, op_id, revision, deadline = (
                snapshot
            )

            if (
                state is not ProtocolState.WAIT_M3
                or operation not in (
                    OperationState.IDLE,
                    OperationState.READY,
                )
            ):
                return "INVALID_STATE"

            context = handle.context
            key = context.replay_key

            try:

                if operation is OperationState.IDLE:

                    original = self._candidates.get(key)

                    if (
                        type(original) is not M2Candidate
                        or original.context != context
                        or key in self._m4_candidates
                    ):
                        raise RuntimeError(
                            "Invalid M2 cancellation ownership"
                        )

                    original = None

                else:

                    staged = self._m4_candidates.get(key)

                    if (
                        type(staged) is not tuple
                        or len(staged) != 2
                        or key in self._candidates
                    ):
                        raise RuntimeError(
                            "Invalid M4 cancellation ownership"
                        )

                    ticket, candidate = staged

                    if (
                        type(candidate) is not M4Candidate
                        or candidate.context != context
                        or type(ticket) is not OperationTicket
                        or ticket.context != context
                        or ticket.generation != handle.generation
                        or ticket.operation != op_id
                        or ticket.revision != revision
                        or ticket.deadline_ms != deadline
                        or ticket.expected_state
                        is not ProtocolState.WAIT_M3
                        or self._registry.owns_ready(
                            handle, ticket
                        ) is not True
                    ):
                        raise RuntimeError(
                            "M4 cancellation binding mismatch"
                        )

                    staged = None
                    candidate = None

                if self._registry.cancel(
                    handle
                ) != "ABORT_PENDING":
                    raise RuntimeError(
                        "Cancellation unresolved"
                    )

                if operation is OperationState.IDLE:
                    del self._candidates[key]
                else:
                    del self._m4_candidates[key]

                self._abort_owned(
                    handle, revision
                )

                return "ABORTED"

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
                + len(self._m4_candidates)
            )

    def m4_staged_count(self):
        with self._lock:
            return len(self._m4_candidates)

    def registry_count(self):
        with self._lock:
            return self._registry.count()

    def pending_count(self):
        return self._store.pending_count()

    def blocked(self):
        with self._lock:
            return self._blocked
