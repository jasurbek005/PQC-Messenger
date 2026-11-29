"""Responder M4 construction for the research model.

No installation or network publication authority.
Logical secret release is not physical zeroization.
"""

from dataclasses import dataclass

from integrated_v1 import ContextIdentity, Role

from integrated_crypto_v1 import (
    ApplicationKeys,
    checked_frame,
    verify_m2,
    verify_m3,
    make_m4,
    verify_m4,
    application_keys,
)

from integrated_m2_v1 import (
    M2Candidate,
    check_m1_binding,
)


@dataclass(frozen=True, repr=False)
class M4Candidate:
    context: ContextIdentity
    m1: bytes
    m2: bytes
    m3: bytes
    frame: bytes
    keys: ApplicationKeys


def build_m4(context, original, m3):

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.RESPONDER:
        raise ValueError("Invalid responder role")

    if type(original) is not M2Candidate:
        raise ValueError("Invalid M2 candidate")

    if original.context != context:
        raise ValueError("M2 context mismatch")

    m1 = original.m1
    m2 = original.frame
    keys = original.keys

    check_m1_binding(context, m1)

    checked_frame(
        m2, 2, context.handshake_id
    )

    if not verify_m2(m1, m2, keys):
        raise ValueError("Stored MacR mismatch")

    try:
        checked_frame(
            m3, 3, context.handshake_id
        )
    except ValueError:
        return "INVALID_FRAME", None

    if not verify_m3(m1, m2, m3, keys):
        return "INVALID_MACI", None

    frame = checked_frame(
        make_m4(m1, m2, m3, keys),
        4,
        context.handshake_id,
    )

    if not verify_m4(
        m1, m2, m3, frame, keys
    ):
        raise ValueError("Local MacA mismatch")

    derived = application_keys(
        m1, m2, m3, frame, keys
    )

    return "M4_BUILT", M4Candidate(
        context=context,
        m1=m1,
        m2=m2,
        m3=m3,
        frame=frame,
        keys=derived,
    )
