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

from integrated_crypto_v1 import CryptoAdapter
from integrated_retirement_v1 import RetirementRegistry
from integrated_admission_v1 import AdmissionStore
from integrated_m1_v1 import build_m1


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
        self._lock = Lock()
        self._blocked = False

    def _now(self):
        return require_integer(
            self._clock(),
            0,
            MAX_REVISION,
            "time"
        )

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

            status, handle = self._registry.register(
                context, revision, self._now()
            )

            if status != "REGISTERED":
                return status, None

            reserved = False
            reservation_attempted = False
            ticket = None
            candidate = None
            success = False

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

                if not self._registry.advance(
                    handle,
                    ticket,
                    self._now(),
                    current
                ):
                    return "TRANSITION_REJECTED", None

                self._candidates[
                    context.replay_key
                ] = candidate

                success = True

                return "M1_STAGED", handle

            finally:
                if not success:
                    try:
                        if candidate is not None:
                            self._adapter.destroy_ephemeral(
                                candidate.ephemeral_handle
                            )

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

                        if cancelled not in (
                            "WAIT_WORKER",
                            "ABORT_PENDING"
                        ):
                            raise RuntimeError(
                                "Cancellation unresolved"
                            )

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

                    except BaseException:
                        self._blocked = True
                        raise

    def snapshot(self, handle):
        with self._lock:
            return self._registry.snapshot(handle)

    def staged_count(self):
        with self._lock:
            return len(self._candidates)

    def pending_count(self):
        return self._store.pending_count()

    def blocked(self):
        with self._lock:
            return self._blocked
