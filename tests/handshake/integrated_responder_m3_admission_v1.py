"""Durable responder M3/M4 admission research model.

Diagnostic checks only.
No authentication, installation or publication authority.
"""

from integrated_v1 import (
    ContextIdentity,
    Role,
    MAX_REVISION,
    require_revision,
    require_integer,
)

from integrated_crypto_v1 import checked_frame

from integrated_responder_admission_v1 import (
    ResponderAdmissionStore,
)


def check_arguments(
    context,
    revision,
    deadline_ms,
    clock,
):
    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.RESPONDER:
        raise ValueError("Responder role required")

    require_revision(revision)

    require_integer(
        deadline_ms,
        1,
        MAX_REVISION,
        "deadline",
    )

    if not callable(clock):
        raise ValueError("Invalid clock")


class ResponderM3AdmissionStore(
    ResponderAdmissionStore
):

    def inspect_m3_admission(
        self,
        context,
        revision,
        m1,
        m2,
        m3,
        deadline_ms,
        clock,
    ):
        """Inspect durable prerequisites for M3 processing."""

        check_arguments(
            context,
            revision,
            deadline_ms,
            clock,
        )

        try:
            checked_frame(
                m3,
                3,
                context.handshake_id,
            )

        except ValueError:
            return "INVALID_FRAME"

        return self.inspect_m2_staging(
            context,
            revision,
            m1,
            m2,
            deadline_ms,
            clock,
        )

    def inspect_m4_staging(
        self,
        context,
        revision,
        m1,
        m2,
        m3,
        m4,
        deadline_ms,
        clock,
    ):
        """Inspect framing and durable staging prerequisites.

        The coordinator must independently establish
        MacI, MacA, transcript and ticket ownership.

        A successful result does not authorize installation
        or network publication.
        """

        check_arguments(
            context,
            revision,
            deadline_ms,
            clock,
        )

        try:
            checked_frame(
                m4,
                4,
                context.handshake_id,
            )

        except ValueError:
            return "INVALID_FRAME"

        return self.inspect_m3_admission(
            context,
            revision,
            m1,
            m2,
            m3,
            deadline_ms,
            clock,
        )
