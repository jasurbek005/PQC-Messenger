"""Integrated cryptographic research layer.

Real HMAC, HKDF and transcript primitives.
KEM and signature providers are abstract.
Not approved for production use.
"""

import hashlib

from abc import ABC, abstractmethod
from dataclasses import dataclass

from reference_v1 import (
    SD,
    mac,
    verify_mac,
    extract,
    header,
    parse_message,
    transcript,
    derive,
    session_id,
)

from integrated_v1 import (
    Role,
    require_bytes,
)


KEM_PUBLIC_SIZE = 1216
KEM_CIPHERTEXT_SIZE = 1120
SHARED_SECRET_SIZE = 32
SIGNATURE_SIZE = 3373

INIT_CONTEXT = b"PQC-Messenger-HS-v1-INIT"
RESPONSE_CONTEXT = b"PQC-Messenger-HS-v1-RESPONSE"


class CryptoAdapter(ABC):

    @abstractmethod
    def generate_ephemeral(self):
        """Return ephemeral public key and private handle."""
        raise NotImplementedError

    @abstractmethod
    def validate_kem_public(self, public_key):
        raise NotImplementedError

    @abstractmethod
    def encapsulate(self, public_key):
        """Return ciphertext and shared secret."""
        raise NotImplementedError

    @abstractmethod
    def decapsulate(self, private_handle, ciphertext):
        """Borrow a live ephemeral private handle.

        Return exactly 32 immutable shared-secret bytes.

        Ownership remains with the caller.
        Decapsulation must not consume, destroy,
        replace or invalidate the private handle.

        Successful return must leave the handle
        reusable for another authorized attempt.

        Invalid MacR is handled by the coordinator.
        It must not require generating a new key.

        Provider exceptions are fatal to the current
        handshake. The coordinator must resolve
        ownership and cleanup before retirement.

        This contract does not guarantee physical
        zeroization or provider conformance.
        """
        raise NotImplementedError

    @abstractmethod
    def sign(self, identity_handle, message, context):
        raise NotImplementedError

    @abstractmethod
    def verify(self, public_key, message, signature, context):
        raise NotImplementedError

    @abstractmethod
    def destroy_ephemeral(self, private_handle):
        raise NotImplementedError


def checked_frame(message, kind, handshake_id):
    require_bytes(handshake_id, 32, "handshake ID")

    sizes = {
        1: 8601,
        2: 4601,
        3: 76,
        4: 76,
    }

    if kind not in sizes:
        raise ValueError("Invalid frame type")

    require_bytes(message, sizes[kind], "frame")

    result = parse_message(message, kind)

    if result[12:44] != handshake_id:
        raise ValueError("Handshake ID mismatch")

    return result


def checked_s2(s2, handshake_id):
    require_bytes(s2, 4569, "S2")
    require_bytes(handshake_id, 32, "handshake ID")

    if s2[:12] != header(2):
        raise ValueError("Invalid S2 header")

    if s2[12:44] != handshake_id:
        raise ValueError("S2 handshake ID mismatch")

    return s2


@dataclass(frozen=True, repr=False)
class ConfirmationKeys:
    responder: bytes
    initiator: bytes
    acknowledgement: bytes
    application_root: bytes

    def __post_init__(self):
        for value in (
            self.responder,
            self.initiator,
            self.acknowledgement,
            self.application_root,
        ):
            require_bytes(value, 32, "derived key")


@dataclass(frozen=True, repr=False)
class ApplicationKeys:
    sid: str
    th5: bytes
    i2r: bytes
    r2i: bytes

    def __post_init__(self):
        require_bytes(self.th5, 64, "TH5")
        require_bytes(self.i2r, 32, "I2R")
        require_bytes(self.r2i, 32, "R2I")

        if self.sid != session_id(self.th5):
            raise ValueError("Session ID mismatch")

        if self.i2r == self.r2i:
            raise ValueError("Directional key collision")

    def directional(self, role):
        if role is Role.INITIATOR:
            return self.i2r, self.r2i

        if role is Role.RESPONDER:
            return self.r2i, self.i2r

        raise ValueError("Invalid role")


def confirmation_keys(shared_secret, m1, s2):
    require_bytes(shared_secret, 32, "shared secret")
    require_bytes(m1, 8601, "M1")

    hid = m1[12:44]

    checked_frame(m1, 1, hid)
    checked_s2(s2, hid)

    th2 = transcript(2, m1 + s2)

    salt = hashlib.sha256(SD + th2).digest()
    prk = extract(salt, shared_secret)

    return ConfirmationKeys(
        derive(prk, 1, th2),
        derive(prk, 2, th2),
        derive(prk, 3, th2),
        derive(prk, 4, th2),
    )


def make_m2(m1, s2, keys):
    require_bytes(m1, 8601, "M1")

    hid = m1[12:44]

    checked_frame(m1, 1, hid)
    checked_s2(s2, hid)

    th2 = transcript(2, m1 + s2)

    return s2 + mac(keys.responder, th2)


def verify_m2(m1, m2, keys):
    require_bytes(m1, 8601, "M1")

    hid = m1[12:44]

    checked_frame(m1, 1, hid)
    checked_frame(m2, 2, hid)

    th2 = transcript(2, m1 + m2[:4569])

    return verify_mac(
        keys.responder,
        th2,
        m2[4569:]
    )


def make_m3(m1, m2, keys):
    if not verify_m2(m1, m2, keys):
        raise ValueError("Invalid MacR")

    hid = m1[12:44]

    prefix = header(3) + hid
    th3 = transcript(3, m1 + m2)

    return prefix + mac(
        keys.initiator,
        th3 + prefix
    )


def verify_m3(m1, m2, m3, keys):
    if not verify_m2(m1, m2, keys):
        return False

    hid = m1[12:44]

    checked_frame(m3, 3, hid)

    th3 = transcript(3, m1 + m2)

    return verify_mac(
        keys.initiator,
        th3 + m3[:44],
        m3[44:]
    )


def make_m4(m1, m2, m3, keys):
    if not verify_m3(m1, m2, m3, keys):
        raise ValueError("Invalid MacI")

    hid = m1[12:44]

    prefix = header(4) + hid
    th4 = transcript(4, m1 + m2 + m3)

    return prefix + mac(
        keys.acknowledgement,
        th4 + prefix
    )


def verify_m4(m1, m2, m3, m4, keys):
    if not verify_m3(m1, m2, m3, keys):
        return False

    hid = m1[12:44]

    checked_frame(m4, 4, hid)

    th4 = transcript(4, m1 + m2 + m3)

    return verify_mac(
        keys.acknowledgement,
        th4 + m4[:44],
        m4[44:]
    )


def application_keys(m1, m2, m3, m4, keys):
    if not verify_m4(m1, m2, m3, m4, keys):
        raise ValueError("Invalid confirmation chain")

    th5 = transcript(
        5, m1 + m2 + m3 + m4
    )

    return ApplicationKeys(
        session_id(th5),
        th5,
        derive(keys.application_root, 5, th5),
        derive(keys.application_root, 6, th5),
    )
