"""Canonical initiator M3 construction.

Research prototype only.

The coordinator must authenticate M2 before
authorizing decapsulation.

This module does not own ephemeral private keys,
operation tickets, network publication or session
installation authority.
"""

from dataclasses import dataclass

from integrated_v1 import (
    ContextIdentity,
    Role,
    require_bytes,
)

from integrated_crypto_v1 import (
    CryptoAdapter,
    ConfirmationKeys,
    checked_frame,
    confirmation_keys,
    verify_m2,
    make_m3,
    verify_m3,
)

from integrated_m2_v1 import (
    check_m1_binding,
    verify_m2_signature,
)


@dataclass(frozen=True, repr=False)
class M3Candidate:
    context: ContextIdentity
    m1: bytes
    m2: bytes
    frame: bytes
    keys: ConfirmationKeys


def build_m3(
    adapter,
    context,
    m1,
    m2,
    shared_secret,
):
    """Construct M3 from a decapsulation result.

    The caller must have verified the M2 signature
    before performing decapsulation.

    Signature verification is repeated here as
    a defensive check.

    Returns:
        AUTHENTICATION_FAILED, None
        INVALID_MACR, None
        M3_BUILT, M3Candidate

    A candidate is not publication authority.
    """

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid adapter")

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.INITIATOR:
        raise ValueError("Initiator role required")

    check_m1_binding(context, m1)

    checked_frame(
        m2, 2, context.handshake_id
    )

    require_bytes(
        shared_secret, 32, "shared secret"
    )

    if not verify_m2_signature(
        adapter, context, m1, m2
    ):
        return "AUTHENTICATION_FAILED", None

    keys = confirmation_keys(
        shared_secret,
        m1,
        m2[:4569],
    )

    if not verify_m2(m1, m2, keys):
        return "INVALID_MACR", None

    frame = checked_frame(
        make_m3(m1, m2, keys),
        3,
        context.handshake_id,
    )

    if not verify_m3(
        m1, m2, frame, keys
    ):
        raise ValueError("Local MacI mismatch")

    return "M3_BUILT", M3Candidate(
        context=context,
        m1=m1,
        m2=m2,
        frame=frame,
        keys=keys,
    )
