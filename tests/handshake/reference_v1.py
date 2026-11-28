"""Public synthetic fixtures only.

Not a production handshake implementation.
No real KEM, signatures, trust or activation.
"""

import hashlib
import hmac
import json
import struct

TD = b"PQC-Messenger-HS-v1-Transcript"
KD = b"PQC-Messenger-HS-v1-KDF"
SD = b"PQC-Messenger-HS-v1-ExtractSalt"
SID_DOMAIN = b"PQC-Messenger-HS-v1-SessionID"

SIZES = {
    1: 8601,
    2: 4601,
    3: 76,
    4: 76
}


def mac(key, data):
    return hmac.digest(key, data, "sha256")


def verify_mac(key, data, tag):
    if len(key) != 32 or len(tag) != 32:
        return False

    return hmac.compare_digest(
        mac(key, data), tag
    )


def extract(salt, ikm):
    return mac(salt or bytes(32), ikm)


def expand(prk, info, length):
    if len(prk) != 32:
        raise ValueError("Invalid PRK")

    if not 1 <= length <= 8160:
        raise ValueError("Invalid output length")

    output = bytearray()
    previous = b""

    for counter in range(
        1, (length + 31) // 32 + 1
    ):
        previous = mac(
            prk,
            previous + info + bytes([counter])
        )

        output.extend(previous)

    return bytes(output[:length])


def header(kind):
    if kind not in SIZES:
        raise ValueError("Invalid message type")

    return struct.pack(
        ">4sBBHI",
        b"PQCH", 1, kind, 1,
        SIZES[kind] - 12
    )


def parse_message(message, expected_type):
    message = bytes(message)

    if expected_type not in SIZES:
        raise ValueError("Invalid expected type")

    if len(message) != SIZES[expected_type]:
        raise ValueError("Invalid message length")

    if message[:12] != header(expected_type):
        raise ValueError("Invalid header")

    return message


def transcript(stage, payload):
    expected_sizes = {
        1: 8601,
        2: 13170,
        3: 13202,
        4: 13278,
        5: 13354
    }

    if stage not in expected_sizes:
        raise ValueError("Invalid stage")

    if len(payload) != expected_sizes[stage]:
        raise ValueError("Invalid transcript size")

    return hashlib.sha512(
        TD + bytes([stage]) + payload
    ).digest()


def info(key_id, digest):
    if key_id not in range(1, 7):
        raise ValueError("Invalid key ID")

    if len(digest) != 64:
        raise ValueError("Invalid transcript")

    return (
        KD
        + struct.pack(">BH", key_id, 32)
        + digest
    )


def derive(parent, key_id, digest):
    return expand(
        parent, info(key_id, digest), 32
    )


def session_id(digest):
    if len(digest) != 64:
        raise ValueError("Invalid transcript")

    return hashlib.sha256(
        SID_DOMAIN + digest
    ).hexdigest()


def fixture(size, label):
    return hashlib.shake_256(label).digest(size)


def build_fixture():
    ss = bytes(range(32))

    m1 = header(1) + fixture(8589, b"M1")

    s2 = header(2) + fixture(4557, b"S2")
    s2 = s2[:12] + m1[12:44] + s2[44:]

    th1 = transcript(1, m1)
    th2 = transcript(2, m1 + s2)

    salt = hashlib.sha256(SD + th2).digest()
    prk = extract(salt, ss)

    kr = derive(prk, 1, th2)
    ki = derive(prk, 2, th2)
    ka = derive(prk, 3, th2)
    root = derive(prk, 4, th2)

    tag_r = mac(kr, th2)
    m2 = s2 + tag_r

    th3 = transcript(3, m1 + m2)

    p3 = header(3) + m1[12:44]
    tag_i = mac(ki, th3 + p3)
    m3 = p3 + tag_i

    th4 = transcript(4, m1 + m2 + m3)

    p4 = header(4) + m1[12:44]
    tag_a = mac(ka, th4 + p4)
    m4 = p4 + tag_a

    th5 = transcript(5, m1 + m2 + m3 + m4)

    i2r = derive(root, 5, th5)
    r2i = derive(root, 6, th5)

    values = {
        "shared_secret": ss,
        "handshake_id": m1[12:44],
        "m1": m1,
        "m2": m2,
        "m3": m3,
        "m4": m4,
        "th1": th1,
        "th2": th2,
        "th3": th3,
        "th4": th4,
        "th5": th5,
        "salt": salt,
        "prk": prk,
        "confirm_responder": kr,
        "confirm_initiator": ki,
        "ack_responder": ka,
        "application_root": root,
        "i2r": i2r,
        "r2i": r2i,
        "mac_r": tag_r,
        "mac_i": tag_i,
        "mac_a": tag_a
    }

    result = {
        name: value.hex()
        for name, value in values.items()
    }

    result["session_id"] = session_id(th5)
    result["version"] = 1
    result["suite"] = 1
    result["synthetic_only"] = True

    return result


if __name__ == "__main__":
    print(json.dumps(
        build_fixture(),
        indent=2,
        sort_keys=True
    ))
