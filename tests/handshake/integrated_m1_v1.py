"""Canonical M1 construction and verification.

Research reference only.
Security depends on the injected cryptographic adapter.
No publication or durable installation authority.
"""

from dataclasses import dataclass

from integrated_v1 import (
    ContextIdentity,
    Role,
    require_bytes,
)

from integrated_crypto_v1 import (
    CryptoAdapter,
    KEM_PUBLIC_SIZE,
    SIGNATURE_SIZE,
    INIT_CONTEXT,
    checked_frame,
)

from reference_v1 import header


class EphemeralCleanupError(RuntimeError):
    """Provider cleanup outcome is uncertain."""

    def __init__(self, private_handle):
        super().__init__("Ephemeral cleanup unresolved")
        self.private_handle = private_handle


class EphemeralGenerationError(RuntimeError):
    """Provider generation outcome is uncertain."""


@dataclass(frozen=True, repr=False)
class M1Candidate:
    context: ContextIdentity
    frame: bytes
    ephemeral_handle: object


def build_m1(adapter, context, identity_handle):

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid crypto adapter")

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.INITIATOR:
        raise ValueError("Initiator role required")

    try:
        public_key, private_handle = (
            adapter.generate_ephemeral()
        )
    except BaseException as exc:
        raise EphemeralGenerationError(
            "Ephemeral generation unresolved"
        ) from exc

    success = False

    try:
        require_bytes(
            public_key,
            KEM_PUBLIC_SIZE,
            "ephemeral public key"
        )

        if private_handle is None:
            raise ValueError("Missing private handle")

        if adapter.validate_kem_public(
            public_key
        ) is not True:
            raise ValueError("Invalid KEM public key")

        prefix = (
            header(1)
            + context.handshake_id
            + context.local_identity
            + context.peer_identity
            + public_key
        )

        require_bytes(prefix, 5228, "M1 prefix")

        signature = adapter.sign(
            identity_handle,
            prefix,
            INIT_CONTEXT
        )

        require_bytes(
            signature,
            SIGNATURE_SIZE,
            "initiator signature"
        )

        if adapter.verify(
            context.local_identity,
            prefix,
            signature,
            INIT_CONTEXT
        ) is not True:
            raise ValueError("Local signature mismatch")

        frame = checked_frame(
            prefix + signature,
            1,
            context.handshake_id
        )

        result = M1Candidate(
            context,
            frame,
            private_handle
        )

        success = True

        return result

    finally:
        if not success and private_handle is not None:
            try:
                adapter.destroy_ephemeral(private_handle)
            except BaseException as exc:
                raise EphemeralCleanupError(
                    private_handle
                ) from exc


def verify_m1(adapter, context, frame):

    if not isinstance(adapter, CryptoAdapter):
        raise ValueError("Invalid crypto adapter")

    if type(context) is not ContextIdentity:
        raise ValueError("Invalid context")

    if context.role is not Role.RESPONDER:
        raise ValueError("Responder role required")

    try:
        checked_frame(
            frame, 1, context.handshake_id
        )
    except ValueError:
        return False

    if frame[44:2028] != context.peer_identity:
        return False

    if frame[2028:4012] != context.local_identity:
        return False

    if adapter.verify(
        context.peer_identity,
        frame[:5228],
        frame[5228:],
        INIT_CONTEXT
    ) is not True:
        return False

    return adapter.validate_kem_public(
        frame[4012:5228]
    ) is True
