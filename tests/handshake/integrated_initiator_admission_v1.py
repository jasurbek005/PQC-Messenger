"""Initiator M2 admission and M3 staging prerequisites.

Research prototype only.

Successful inspection is diagnostic, not an operation
ticket, network publication capability or installation
authorization.
"""

from dataclasses import dataclass

from integrated_v1 import (
    ContextIdentity,
    Role,
    MAX_REVISION,
    require_revision,
    require_integer,
)

from integrated_crypto_v1 import (
    CryptoAdapter,
    checked_frame,
)

from integrated_m2_v1 import (
    check_m1_binding,
    verify_m2_signature,
)

from integrated_admission_v1 import AdmissionStore


@dataclass(frozen=True, repr=False)
class AuthenticatedM2:
    context: ContextIdentity
    revision: int
    m1: bytes
    frame: bytes
    deadline_ms: int


def check_arguments(context, revision, deadline_ms, clock):

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.INITIATOR:
        raise ValueError("Initiator role required")

    require_revision(revision)

    require_integer(
        deadline_ms,
        1,
        MAX_REVISION,
        "deadline",
    )

    if not callable(clock):
        raise ValueError("Invalid clock")


class InitiatorAdmissionStore(AdmissionStore):

    def inspect_m2_admission(
        self,
        context,
        revision,
        m1,
        m2,
        deadline_ms,
        clock,
    ):
        """Inspect durable prerequisites before M2 processing."""

        check_arguments(
            context, revision, deadline_ms, clock
        )

        try:
            check_m1_binding(context, m1)

            checked_frame(
                m2, 2, context.handshake_id
            )

        except ValueError:
            return "INVALID_FRAME"

        return self.inspect_m1_publication(
            context,
            revision,
            m1,
            deadline_ms,
            clock,
        )

    def inspect_m3_staging(
        self,
        context,
        revision,
        m1,
        m2,
        m3,
        deadline_ms,
        clock,
    ):
        """Inspect framing and durable staging prerequisites.

        The coordinator must independently establish
        authentication, MacR, MacI and ticket ownership.
        """

        check_arguments(
            context, revision, deadline_ms, clock
        )

        try:
            checked_frame(
                m3, 3, context.handshake_id
            )

        except ValueError:
            return "INVALID_FRAME"

        return self.inspect_m2_admission(
            context,
            revision,
            m1,
            m2,
            deadline_ms,
            clock,
        )


def authenticate_m2(
    store,
    adapter,
    context,
    revision,
    m1,
    m2,
    deadline_ms,
    clock,
):
    """Authenticate responder signature before decapsulation.

    The original handshake deadline and revision must
    come from the coordinator's live context.

    This function performs no KEM operation.
    """

    if not isinstance(store, InitiatorAdmissionStore):
        raise ValueError("Invalid store")

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid adapter")

    check_arguments(
        context, revision, deadline_ms, clock
    )

    last_ms = require_integer(
        clock(), 0, MAX_REVISION, "time"
    )

    def checked_clock():

        nonlocal last_ms

        last_ms = require_integer(
            clock(),
            last_ms,
            MAX_REVISION,
            "time",
        )

        return last_ms

    if last_ms >= deadline_ms:
        return "EXPIRED", None

    status = store.inspect_m2_admission(
        context,
        revision,
        m1,
        m2,
        deadline_ms,
        checked_clock,
    )

    if status != "PREREQUISITES_MET":
        return status, None

    if not verify_m2_signature(
        adapter, context, m1, m2
    ):
        return "AUTHENTICATION_FAILED", None

    status = store.inspect_m2_admission(
        context,
        revision,
        m1,
        m2,
        deadline_ms,
        checked_clock,
    )

    if status != "PREREQUISITES_MET":
        return status, None

    return "AUTHENTICATED", AuthenticatedM2(
        context=context,
        revision=revision,
        m1=m1,
        frame=m2,
        deadline_ms=deadline_ms,
    )
