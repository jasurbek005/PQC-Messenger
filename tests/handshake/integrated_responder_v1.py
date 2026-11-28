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
    require_bytes,
    require_integer,
)

from integrated_crypto_v1 import CryptoAdapter
from integrated_retirement_v1 import RetirementRegistry
from integrated_m2_v1 import build_m2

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

                        cancelled = self._registry.cancel(
                            handle
                        )

                        if cancelled == "WAIT_WORKER":
                            if not self._registry.worker_returned(
                                handle, ticket
                            ):
                                raise RuntimeError(
                                    "Worker acknowledgement failed"
                                )

                        elif cancelled != "ABORT_PENDING":
                            raise RuntimeError(
                                "Cancellation unresolved"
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

    def cancel_staged(self, handle):
        """Logical cancellation before installation intent."""

        with self._lock:

            if self._blocked:
                return "COORDINATOR_BLOCKED"

            snapshot = self._registry.snapshot(handle)

            if snapshot is None:
                return "NOT_FOUND"

            state, operation, _, revision, _ = snapshot

            if (
                state is not ProtocolState.WAIT_M3
                or operation is not OperationState.IDLE
            ):
                return "INVALID_STATE"

            key = handle.context.replay_key

            if key not in self._candidates:
                self._blocked = True
                raise RuntimeError(
                    "Staged candidate missing"
                )

            try:

                if self._registry.cancel(
                    handle
                ) != "ABORT_PENDING":
                    raise RuntimeError(
                        "Cancellation unresolved"
                    )

                del self._candidates[key]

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
            return len(self._candidates)

    def registry_count(self):
        with self._lock:
            return self._registry.count()

    def pending_count(self):
        return self._store.pending_count()

    def blocked(self):
        with self._lock:
            return self._blocked
