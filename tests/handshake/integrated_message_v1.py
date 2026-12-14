"""Local research packets. No network transport or persistent traffic authorization."""
from contextlib import closing
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from integrated_managed_recovery_v1 import recover_in_transaction
from integrated_v1 import Role


HEADER = struct.Struct(">4sBB32sQI")
MAX_BODY = 65536
LIMIT = 1 << 24
DOMAIN = b"PQC-Messenger/host-message/v1\x00"


class MessageRejected(ValueError):
    pass


def validate_payload(data, sending):
    minimum, maximum = ((1, MAX_BODY) if sending else
                        (HEADER.size + 17, HEADER.size + MAX_BODY + 16))
    if type(data) is not bytes or not minimum <= len(data) <= maximum:
        raise MessageRejected("Invalid payload type or length")


def _nonce(role, counter):
    return struct.pack(">IQ", int(role), counter)


def _seal(key, item, counter, body):
    role = item.context.role
    header = HEADER.pack(b"PQCM", 1, int(role), bytes.fromhex(item.sid), counter, len(body))
    return header + AESGCM(key).encrypt(_nonce(role, counter), body, DOMAIN + header)


def _open(key, item, last, packet):
    magic, version, sender, sid, counter, size = HEADER.unpack_from(packet)
    expected = Role.RESPONDER if item.context.role is Role.INITIATOR else Role.INITIATOR
    if (magic != b"PQCM" or version != 1 or sender != int(expected)
            or sid != bytes.fromhex(item.sid) or counter >= LIMIT
            or size != len(packet) - HEADER.size - 16
            or (last is not None and counter <= last)):
        raise MessageRejected("Message rejected")
    try:
        body = AESGCM(key).decrypt(_nonce(sender, counter), packet[HEADER.size:],
                                   DOMAIN + packet[:HEADER.size])
    except InvalidTag:
        raise MessageRejected("Message rejected") from None
    return counter, body


def process(db, protector, item, action, data, expected):
    if protector is None or not db.in_transaction:
        raise MessageRejected("Protected transaction required")
    if recover_in_transaction(db, "inspect", item, True, protector=protector) != "COMPLETE":
        raise MessageRejected("Session unavailable")
    with closing(db.execute(
        """SELECT w.blob,o.next_counter,i.last_counter FROM main.wrapped_keys w
           JOIN main.outgoing o USING(sid) JOIN main.incoming i USING(sid)
           WHERE w.sid=?""", (item.sid,)
    )) as cursor:
        wrapped, outgoing, incoming = cursor.fetchone()
    if (outgoing, incoming) != expected:
        raise MessageRejected("Session counter mismatch")
    if action == "reserve":
        if outgoing >= LIMIT:
            raise MessageRejected("Session message limit reached")
        with closing(db.execute(
            "UPDATE main.outgoing SET next_counter=? WHERE sid=? AND next_counter=?",
            (outgoing + 1, item.sid, outgoing)
        )) as cursor:
            if cursor.rowcount != 1:
                raise MessageRejected("Counter reservation failed")
        return outgoing
    send, receive = protector.unwrap(item, wrapped)
    if action == "seal":
        if outgoing < 1:
            raise MessageRejected("Missing reservation")
        return _seal(send, item, outgoing - 1, data)
    if action != "open":
        raise MessageRejected("Unsupported message operation")
    counter, body = _open(receive, item, incoming, data)
    with closing(db.execute(
        "UPDATE main.incoming SET last_counter=? WHERE sid=? AND last_counter IS ?",
        (counter, item.sid, incoming)
    )) as cursor:
        if cursor.rowcount != 1:
            raise MessageRejected("Replay update failed")
    return counter, body
