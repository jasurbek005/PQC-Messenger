"""Offline C3-C reference checks. Synthetic credentials only. No network or DB."""
import hashlib
import hmac
import struct
import unittest

C = 131072
M = 16 * C
ZERO = bytes(32)
S, R, X, Q, T, KF, KR = [bytes([i])*32 for i in range(1, 8)]
BOX = {s: bytes([s[0]+10])*32 for s in (S, R, X)}
W = BOX[R]
MANIFEST = bytes(66)
PROOF = bytes(82)


def require(ok):
    if not ok:
        raise ValueError("invalid or unauthorized")


def sha(data):
    return hashlib.sha256(data).digest()


def mac(key, data):
    return hmac.digest(key, data, "sha256")


def tags(q=Q, expiry=600, sender=S, recipient=R, forward=KF, reverse=KR):
    # One 32-byte HKDF output block per label. All inputs are test fixtures.
    head = (b"PQCM/media/support/1" + sender + recipient + sha(BOX[sender]) +
            sha(BOX[recipient]) + q + struct.pack(">QIIH", expiry, M, C, 16))

    def tag(root, label, extra=b""):
        info = head + label
        key = mac(mac(q, root), info + b"\x01")
        return mac(key, info + extra)

    challenge = tag(forward, b"/challenge")
    return challenge, tag(reverse, b"/reply", challenge)


def route(reader, writer, incoming=False):
    readers = {sha(k): k for k in BOX}
    writers = {sha(v): k for k, v in BOX.items()}
    a, b = readers.get(sha(reader)), writers.get(sha(writer))
    require(a and b and a != b)
    return (b, a) if incoming else (a, b)


def parse(frame):
    require(102 <= len(frame) <= 143360)
    magic, ver, op, reader, writer, tid = struct.unpack(">4sBB32s32s32s", frame[:102])
    require(magic == b"PQMT" and ver == 1)
    require(op in (1, 2, 3, 4, *range(10, 19)))
    require((tid == ZERO) == (op in (2, 14)))
    pair = route(reader, writer, op in (2, 3, 14, 15, 16, 17))
    body = frame[102:]
    if op == 10:
        require(len(body) >= 40)
        q, size, n, length = struct.unpack(">32sIHH", body[:40])
        require(q != ZERO and 1 <= size <= M and n == (size+C-1)//C)
        require(66 <= length <= 444 and len(body) == 40 + length)
    elif op == 11:
        require(19 <= len(body) <= C+18)
        require(int.from_bytes(body[:2], "big") < 16)
    else:
        require(len(body) == {1: 40, 3: 32, 15: 2, 16: 82}.get(op, 0))
        if op == 15:
            require(int.from_bytes(body, "big") < 16)
    return pair, tid, body


def frame(op, body=b"", tid=T, reader=S, writer=W):
    return struct.pack(">4sBB32s32s32s", b"PQMT", 1, op, reader, writer, tid) + body


def reserve(size=1, n=1, manifest=MANIFEST):
    return struct.pack(">32sIHH", Q, size, n, len(manifest)) + manifest


class Model:
    """Single destination, already negotiated. No simulation of SQL isolation."""
    def __init__(self):
        self.rows = {}
        self.now = 0
        self.starts = {}

    def expire(self):
        for key, row in list(self.rows.items()):
            if row["state"] < 4 and self.now >= row["until"]:
                self.end(row, 7, row["until"])
            if row["state"] >= 4 and self.now >= row["until"]:
                del self.rows[key]

    def end(self, row, state, when):
        row.update(state=state, until=when+604800, chunks={})

    def start(self, tid=T, size=1):
        self.expire()
        pair, tid, body = parse(frame(10, reserve(size, (size+C-1)//C), tid))
        key = pair, tid
        if key in self.rows:
            require(self.rows[key]["hash"] == sha(body))
            return self.rows[key]
        active = [r for r in self.rows.values() if r["state"] < 4]
        day = self.now // 86400
        require(len(active) < 2 and sum(r["size"] for r in active)+size <= 2*M)
        require(self.starts.get(day, 0) < 8 and len(self.rows) < 256)
        self.starts[day] = self.starts.get(day, 0)+1
        self.rows[key] = dict(hash=sha(body), size=size, chunks={}, state=1, until=self.now+86400)
        return self.rows[key]

    def apply(self, op, body=b"", tid=T, actor=None):
        self.expire()
        reader, writer = actor or ((R, BOX[S]) if op in (15, 16, 17) else (S, W))
        pair, tid, body = parse(frame(op, body, tid, reader, writer))
        require((pair, tid) in self.rows)
        row = self.rows[pair, tid]
        state, chunks = row["state"], row["chunks"]
        size = row["size"]
        n = (size+C-1)//C
        if op == 11:
            i = int.from_bytes(body[:2], "big")
            require(i < n and len(body[2:]) == min(C, size-i*C)+16)
            if i in chunks:
                require(chunks[i] == body[2:])
            else:
                require(state in (1, 2))
                chunks[i] = body[2:]
                row["state"] = 2
        elif op == 12:
            if state not in (3, 4):
                require(state == 2 and len(chunks) == n)
                row["state"] = 3
        elif op == 15:
            i = int.from_bytes(body, "big")
            require(state == 3 and i in chunks)
            return chunks[i]
        elif op in (16, 17, 18):
            target = {16: 4, 17: 5, 18: 6}[op]
            if state == target:
                require(row.get("proof", b"") == body)
            else:
                require(state == 3 or (op == 18 and state in (1, 2)))
                self.end(row, target, self.now)
                if op == 16:
                    row["proof"] = body
        else:
            require(op == 13)
        return row["state"]


class Contract(unittest.TestCase):
    def setUp(self):
        self.m = Model()
        self.row = self.m.start()

    def committed(self):
        self.m.apply(11, bytes(19))
        self.m.apply(12)

    def test_header(self):
        self.assertEqual(len(frame(13)), 102)
        for f in (frame(13)[:-1], frame(13)+b"x", frame(13)[::-1], frame(99),
                  frame(13, tid=ZERO), frame(14), frame(13, bytes(143360))):
            self.assertRaises(ValueError, parse, f)

    def test_mailbox_binding(self):
        self.assertEqual(route(S, W), route(R, BOX[S], True))
        for creds in ((S, sha(W)), (W, S), (S, BOX[S]), (ZERO, W)):
            self.assertRaises(ValueError, route, *creds)

    def test_cross_route(self):
        self.committed()
        self.assertRaises(ValueError, self.m.apply, 15, bytes(2), actor=(X, BOX[S]))
        self.assertRaises(ValueError, self.m.apply, 18, actor=(R, BOX[S]))

    def test_control_vector(self):
        self.assertEqual([v.hex() for v in tags()], VECTOR)
        self.assertNotEqual(tags()[0], tags(expiry=601)[0])
        self.assertNotEqual(tags()[1], tags(reverse=KF)[1])
        self.assertNotEqual(tags()[1], tags(sender=X)[1])

    def test_bounds(self):
        parse(frame(10, reserve(M, 16, bytes(444))))
        for body in (reserve(0), reserve(M+1, 17), reserve(C+1), reserve(1, 1, bytes(65)),
                     reserve(1, 1, bytes(445)), reserve()+b"x"):
            self.assertRaises(ValueError, parse, frame(10, body))

    def test_idempotent_reserve(self):
        self.m.now = 10
        self.assertEqual(self.m.start()["until"], 86400)
        self.assertEqual(self.m.starts[0], 1)
        self.assertRaises(ValueError, self.m.start, T, 2)

    def test_duplicate_and_conflict(self):
        self.committed()
        self.assertEqual(self.m.apply(11, bytes(19)), 3)
        self.assertRaises(ValueError, self.m.apply, 11, bytes(18)+b"x")

    def test_short_final_chunk(self):
        self.m.start(Q, C+1)
        self.m.apply(11, bytes(C+18), Q)
        self.assertRaises(ValueError, self.m.apply, 12, b"", Q)
        self.assertRaises(ValueError, self.m.apply, 11, b"\0\1"+bytes(18), Q)
        self.m.apply(11, b"\0\1"+bytes(17), Q)
        self.assertEqual(self.m.apply(12, b"", Q), 3)

    def test_incomplete_hidden(self):
        self.assertRaises(ValueError, self.m.apply, 15, bytes(2))
        self.assertRaises(ValueError, self.m.apply, 16, PROOF)

    def test_receipt(self):
        self.committed()
        self.assertEqual(self.m.apply(15, bytes(2)), bytes(17))
        self.assertRaises(ValueError, self.m.apply, 16, PROOF[:-1])
        self.assertEqual(self.m.apply(16, PROOF), 4)
        self.assertEqual(self.m.apply(16, PROOF), 4)
        self.assertRaises(ValueError, self.m.apply, 16, bytes([1])*82)
        self.assertFalse(self.row["chunks"])

    def test_cancel(self):
        self.assertEqual(self.m.apply(18), 6)
        self.assertEqual(self.m.apply(18), 6)
        self.assertRaises(ValueError, self.m.apply, 11, bytes(19))

    def test_reject(self):
        self.committed()
        self.assertEqual(self.m.apply(17), 5)
        self.assertRaises(ValueError, self.m.apply, 16, PROOF)

    def test_expiry(self):
        self.committed()
        self.m.now = 86400
        self.assertRaises(ValueError, self.m.apply, 16, PROOF)
        self.assertEqual(self.m.apply(13), 7)
        self.m.now += 604800
        self.assertRaises(ValueError, self.m.apply, 13)

    def test_capacity(self):
        self.m.start(Q)
        self.assertRaises(ValueError, self.m.start, X)
        self.m.apply(18)
        self.m.start(X)

    def test_daily(self):
        self.m.apply(18)
        for i in range(20, 27):
            t = bytes([i])*32
            self.m.start(t)
            self.m.apply(18, tid=t)
        self.assertRaises(ValueError, self.m.start, X)
        self.m.now = 86400
        self.m.start(X)


VECTOR = ['584d48751374742b47ed53db17d41efa5e5311c991b1d975b56d0284b8032242', '5dabd12c221b0433e4e5dfbfef7c9c4bf99faae330df8f72ade65b05d882c728']

if __name__ == "__main__":
    unittest.main(verbosity=2)
