"""Linux research AES-256-GCM wrapping. Caller supplies a dedicated, stable KEK."""
import os
import struct
from contextlib import closing

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from integrated_managed_recovery_v1 import canonical_binding
from integrated_v1 import require_bytes


HEADER = b"\x01\x01"  # format 1, AES-256-GCM
DOMAIN = b"PQC-Messenger/handshake/session-keys\x00"
CHECK = b"PQC-Messenger/handshake/key-check\x00" + HEADER


class KeyProtectionError(ValueError):
    pass


def _aad(binding):
    item = canonical_binding(binding)
    ctx = item.context
    # Fixed lengths. Protocol v1, suite 1, local role and unsigned big-endian integers.
    return b"".join((
        DOMAIN, HEADER, struct.pack(">BHBQQ", 1, 1, int(ctx.role), item.generation, item.revision),
        ctx.local_identity, ctx.peer_identity, ctx.handshake_id, item.replay_key,
        item.installation_id, bytes.fromhex(item.sid), item.th5,
    ))


class SessionKeyProtector:
    def __init__(self, kek):
        require_bytes(kek, 32, "dedicated wrapping key")
        self.__cipher = AESGCM(kek)
        self.__pid = os.getpid()

    def _seal(self, data, aad):
        if self.__pid != os.getpid():
            raise KeyProtectionError("Inherited protector")
        iv = os.urandom(12)
        return iv + self.__cipher.encrypt(iv, data, aad)

    def _open(self, sealed, aad):
        if self.__pid != os.getpid():
            raise KeyProtectionError("Inherited protector")
        try:
            return self.__cipher.decrypt(sealed[:12], sealed[12:], aad)
        except InvalidTag:
            raise KeyProtectionError("Key authentication failed") from None

    def wrap(self, binding, send, receive):
        require_bytes(send, 32, "send key")
        require_bytes(receive, 32, "receive key")
        if send == receive:
            raise KeyProtectionError("Directional key collision")
        return HEADER + self._seal(send + receive, _aad(binding))

    def unwrap(self, binding, record):
        require_bytes(record, 94, "wrapped keys")
        if record[:2] != HEADER:
            raise KeyProtectionError("Unsupported wrapping format")
        pair = self._open(record[2:], _aad(binding))
        if pair[:32] == pair[32:]:
            raise KeyProtectionError("Directional key collision")
        return pair[:32], pair[32:]

    def _new_check(self):
        return self._seal(b"", CHECK)

    def _verify_check(self, db):
        with closing(db.execute("SELECT proof FROM main.key_check WHERE id=1")) as cur:
            row = cur.fetchone()
        if row is None or self._open(row[0], CHECK) != b"":
            raise KeyProtectionError("Missing or invalid key check")
