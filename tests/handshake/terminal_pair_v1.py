"""Linux-only local A/B chat. The KEM and signature providers are synthetic."""
import argparse
import errno
import os
import re
import select
import fcntl
import stat
import time
import struct
import sys
import tempfile
from contextlib import contextmanager, ExitStack

from integrated_initiator_v1 import InitiatorCoordinator
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore
from integrated_message_v1 import HEADER, MAX_BODY, MessageRejected
from integrated_responder_v1 import ResponderCoordinator
from test_integrated_key_protection_v1 import opened
from test_integrated_managed_coordinator_v1 import I, R, LoopbackAdapter

SIZE = struct.Struct(">I")
MAX_PACKET = HEADER.size + MAX_BODY + 16
HELP = "/stats  /packet  /replay  /help  /quit   |   / bilan boshlash uchun // yozing"


def address(room):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", room):
        raise ValueError("Xona nomi yaroqsiz")
    return f"/tmp/pqc-demo-v1-{os.getuid()}-{room}"


class Pipes:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.pending = bytearray()

    def fileno(self):
        return self.reader

    def recv(self, count):
        if self.pending:
            data = self.pending[:count]
            del self.pending[:count]
            return bytes(data)
        if not select.select([self.reader], [], [], 15)[0]:
            raise TimeoutError
        return os.read(self.reader, count)

    def sendall(self, data):
        data = memoryview(data)
        end = time.monotonic() + 15
        while data:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            # Drain the opposite FIFO during simultaneous large sends.
            reading, writing, _ = select.select([self.reader], [self.writer], [], remaining)
            if reading:
                chunk = os.read(self.reader, 4096)
                if not chunk:
                    raise EOFError
                self.pending.extend(chunk)
                if len(self.pending) > 4 * MAX_PACKET:
                    raise ValueError("Buffer limit")
            if writing:
                data = data[os.write(self.writer, data[:4096]):]


@contextmanager
def link(side, room):
    path = address(room)
    with ExitStack() as stack:
        if side == "A":
            try:
                os.mkdir(path, 0o700)
            except FileExistsError:
                pass
        directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, directory)
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError("Xona egasi yoki ruxsati noto‘g‘ri")

        def lock(fd):
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OSError(errno.EADDRINUSE, "Xona band") from None

        def pipe(name, flags):
            fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            stack.callback(os.close, fd)
            st = os.fstat(fd)
            if not stat.S_ISFIFO(st.st_mode) or st.st_uid != os.getuid():
                raise PermissionError("FIFO topilmadi")
            return fd

        if side == "A":
            lock(directory)
            if not os.path.samestat(info, os.stat(path, follow_symlinks=False)):
                raise PermissionError("Xona almashtirilgan")
            stack.callback(os.rmdir, path)
            for name in ("ab", "ba"):
                try:
                    old = os.stat(name, dir_fd=directory, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    if not stat.S_ISFIFO(old.st_mode) or old.st_uid != os.getuid():
                        raise PermissionError("Xona yaroqsiz")
                    os.unlink(name, dir_fd=directory)
                os.mkfifo(name, 0o600, dir_fd=directory)
                stack.callback(os.unlink, name, dir_fd=directory)
            reader = pipe("ba", os.O_RDONLY)
            print("B kutilmoqda", flush=True)
            # B opens its reader first, then sends the local readiness byte.
            select.select([reader], [], [])
            if os.read(reader, 1) != b"B":
                raise EOFError
            writer = pipe("ab", os.O_WRONLY)
        else:
            reader = pipe("ab", os.O_RDONLY)
            lock(reader)
            writer = pipe("ba", os.O_WRONLY)
            os.write(writer, b"B")
        yield Pipes(reader, writer)


def exact(sock, count):
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise EOFError
        buf.extend(chunk)
    return bytes(buf)


def expect(actual, expected):
    if actual != expected:
        raise ValueError("Handshake rad etildi")


def establish(sock, side, store):
    # Only this local fixture reads staged frames. M4 leaves after installation.
    if side == "A":
        coord = InitiatorCoordinator(store, LoopbackAdapter(), I, I)
        status, handle = coord.start(R)
        expect(status, "M1_STAGED")
        key = handle.context.replay_key
        sock.sendall(coord._candidates[key].frame)
        expect(coord.receive_m2(handle, exact(sock, 4601)), "M3_STAGED")
        sock.sendall(coord._m3_candidates[key].frame)
        expect(coord.receive_m4(handle, exact(sock, 76)), "ESTABLISHED")
    else:
        coord = ResponderCoordinator(store, LoopbackAdapter(), R, R)
        status, handle = coord.receive_m1(exact(sock, 8601))
        expect(status, "M2_STAGED")
        key = handle.context.replay_key
        sock.sendall(coord._candidates[key].frame)
        expect(coord.receive_m3(handle, exact(sock, 76)), "M4_STAGED")
        frame = coord._m4_candidates[key][1].frame
        expect(coord.install_staged(handle), "ESTABLISHED")
        sock.sendall(frame)
    return handle


def receive_packet(sock):
    size, = SIZE.unpack(exact(sock, SIZE.size))
    if not HEADER.size + 17 <= size <= MAX_PACKET:
        raise ValueError("Paket uzunligi yaroqsiz")
    return exact(sock, size)


def chat(sock, side, store, handle):
    peer = "B" if side == "A" else "A"
    last = None
    sent = received = 0
    pending = bytearray()
    stdin = sys.stdin.fileno()
    print(f"{side} tayyor. Matn yozib Enter bosing.\n{HELP}", flush=True)
    while True:
        ready = [sock] if sock.pending else select.select([stdin, sock], [], [])[0]
        if sock in ready:
            packet = receive_packet(sock)
            try:
                text = store.decrypt_message(handle, packet).decode("utf-8")
            except MessageRejected:
                print("Takroriy yoki yaroqsiz paket rad etildi.", flush=True)
            else:
                visible = "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)
                print(f"{peer} › {visible}", flush=True)
                received += 1
        if stdin not in ready:
            continue
        data = os.read(stdin, 4096)
        if not data:
            return
        pending.extend(data)
        while b"\n" in pending:
            raw, _, pending = pending.partition(b"\n")
            line = raw.decode("utf-8").removesuffix("\r")
            if not line.strip():
                continue
            if line.startswith("/") and not line.startswith("//"):
                cmd = line.strip().lower()
                if cmd == "/quit":
                    return
                if cmd == "/stats":
                    print(f"Yuborildi {sent}  |  Qabul qilindi {received}", flush=True)
                elif cmd in ("/packet", "/replay"):
                    if last is None:
                        print("Hali xabar yuborilmadi.", flush=True)
                    elif cmd == "/packet":
                        print("HEX", last.hex(), flush=True)
                    else:
                        sock.sendall(SIZE.pack(len(last)) + last)
                        print("Oxirgi paket qayta uzatildi.", flush=True)
                else:
                    print(HELP, flush=True)
                continue
            body = line.removeprefix("/").encode("utf-8")
            if len(body) > MAX_BODY:
                print("Xabar juda uzun.", flush=True)
                continue
            last = store.encrypt_message(handle, body)
            sock.sendall(SIZE.pack(len(last)) + last)
            sent += 1
        if len(pending) > MAX_BODY + 2:
            raise ValueError("Kiritish chegarasi oshdi")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("side", choices=["A", "B"])
    parser.add_argument("--room", default="demo")
    args = parser.parse_args()
    print("PQC Messenger | Lokal sinov | Sintetik handshake. Maxfiy matn yozmang.", flush=True)
    try:
        with link(args.side, args.room) as sock, tempfile.TemporaryDirectory() as tmp:
            with opened(tmp, os.urandom(32), True, "WAL") as (writer, auth, _, _):
                txn = writer.begin_write()
                txn.enroll_peer(R if args.side == "A" else I)
                txn.commit()
                store = ManagedCoordinatorStore(writer, authority=auth)
                handle = establish(sock, args.side, store)
                try:
                    chat(sock, args.side, store, handle)
                finally:
                    store.close_traffic(handle)
    except (KeyboardInterrupt, EOFError, BrokenPipeError, ConnectionResetError):
        pass
    except (OSError, ValueError) as error:
        code = getattr(error, "errno", None)
        print({errno.ENOENT: "Avval A terminalini ishga tushiring.",
               errno.ENXIO: "Avval A terminalini ishga tushiring.",
               errno.ECONNREFUSED: "Avval A terminalini ishga tushiring.",
               errno.EADDRINUSE: "Xona band. Boshqa --room nomini tanlang."}.get(
                   code, "Ulanish yoki paket rad etildi."), file=sys.stderr)
        return 1
    print("Chat tugadi.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
