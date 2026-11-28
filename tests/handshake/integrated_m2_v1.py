"""Canonical M2 construction research reference.

Encapsulation must be authorized by the coordinator.
This module grants no admission, publication or
installation authority.

Immutable Python secret buffers cannot be reliably wiped.
"""

import secrets

from dataclasses import dataclass

from integrated_v1 import (
    ContextIdentity,
    Role,
    require_bytes,
)

from integrated_crypto_v1 import (
    CryptoAdapter,
    ConfirmationKeys,
    KEM_CIPHERTEXT_SIZE,
    SHARED_SECRET_SIZE,
    SIGNATURE_SIZE,
    RESPONSE_CONTEXT,
    checked_frame,
    checked_s2,
    confirmation_keys,
    make_m2,
    verify_m2,
)

from reference_v1 import header


@dataclass(frozen=True, repr=False)
class M2Candidate:
    context: ContextIdentity
    m1: bytes
    frame: bytes
    keys: ConfirmationKeys


def check_m1_binding(context, m1):

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    checked_frame(
        m1, 1, context.handshake_id
    )

    if context.role is Role.RESPONDER:
        initiator = context.peer_identity
        responder = context.local_identity
    else:
        initiator = context.local_identity
        responder = context.peer_identity

    if m1[44:2028] != initiator:
        raise ValueError("Initiator mismatch")

    if m1[2028:4012] != responder:
        raise ValueError("Responder mismatch")


def build_m2(
    adapter,
    context,
    identity_handle,
    m1,
    ciphertext,
    shared_secret,
):
    """Build M2 from coordinator-supplied KEM output.

    Caller must authenticate M1, reserve replay
    identity and authorize encapsulation first.
    """

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid adapter")

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.RESPONDER:
        raise ValueError("Responder role required")

    check_m1_binding(context, m1)

    require_bytes(
        ciphertext,
        KEM_CIPHERTEXT_SIZE,
        "ciphertext"
    )

    require_bytes(
        shared_secret,
        SHARED_SECRET_SIZE,
        "shared secret"
    )

    nonce = secrets.token_bytes(32)

    prefix = (
        header(2)
        + context.handshake_id
        + nonce
        + ciphertext
    )

    require_bytes(prefix, 1196, "B2")

    signed_data = m1 + prefix

    signature = adapter.sign(
        identity_handle,
        signed_data,
        RESPONSE_CONTEXT
    )

    require_bytes(
        signature,
        SIGNATURE_SIZE,
        "responder signature"
    )

    if adapter.verify(
        context.local_identity,
        signed_data,
        signature,
        RESPONSE_CONTEXT
    ) is not True:
        raise ValueError("Local signature mismatch")

    s2 = checked_s2(
        prefix + signature,
        context.handshake_id
    )

    keys = confirmation_keys(
        shared_secret, m1, s2
    )

    frame = checked_frame(
        make_m2(m1, s2, keys),
        2,
        context.handshake_id
    )

    if not verify_m2(m1, frame, keys):
        raise ValueError("Local MacR mismatch")

    return M2Candidate(
        context, m1, frame, keys
    )


def verify_m2_signature(
    adapter, context, m1, frame
):
    """Verify responder signature before decapsulation.

    Does not verify MacR or authorize installation.
    """

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid adapter")

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.INITIATOR:
        raise ValueError("Initiator role required")

    try:
        check_m1_binding(context, m1)

        checked_frame(
            frame, 2, context.handshake_id
        )

    except ValueError:
        return False

    return adapter.verify(
        context.peer_identity,
        m1 + frame[:1196],
        frame[1196:4569],
        RESPONSE_CONTEXT
    ) is True
