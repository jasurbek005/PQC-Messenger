"""Two seats per private room. HTTPS/WSS terminates at the public reverse proxy."""
import hashlib
import argparse
import asyncio
import re
import secrets
import shutil
import time
from aiohttp import web, WSMsgType
from pqc_lan import envelope


class Room:
    def __init__(self):
        self.peers = {}
        self.lock = asyncio.Lock()
        self.paired = False

    async def enter(self, request, seat):
        ws = web.WebSocketResponse(autoclose=False, heartbeat=25, compress=False, max_msg_size=65603)
        try:
            async with self.lock:
                if seat in self.peers or self.paired:
                    raise web.HTTPConflict()
                await ws.prepare(request)
                self.peers[seat] = ws
                if len(self.peers) == 1:
                    await ws.send_str("WAIT")
                else:
                    for peer in self.peers.values():
                        await peer.send_str("READY")
                    self.paired = True
            count, start = 0, time.monotonic()
            while True:
                try:
                    msg = await ws.receive(timeout=300 if self.paired else 120)
                except asyncio.TimeoutError:
                    break
                if msg.type != WSMsgType.BINARY or not envelope(msg.data):
                    break
                now = time.monotonic()
                if now - start >= 1:
                    count, start = 0, now
                count += 1
                if count > 40:
                    break
                async with self.lock:
                    if not self.paired or self.peers.get(seat) is not ws:
                        break
                    other = self.peers.get(1-seat)
                if other is None or other.closed:
                    break
                await asyncio.wait_for(other.send_bytes(msg.data), 10)
        except (ConnectionError, asyncio.TimeoutError):
            pass
        finally:
            async with self.lock:
                closing = []
                if self.peers.get(seat) is ws:
                    closing = list(self.peers.values())
                    self.peers.clear()
                    self.paired = False
            await asyncio.shield(asyncio.gather(*(p.close(code=1001) for p in closing), return_exceptions=True))
        return ws


class Directory:
    """Online rendezvous only. The client checks the key and confirms trust."""
    def __init__(self, token, expires, seats, rooms):
        self.token = token
        self.expires = expires
        self.waiting = {}
        self.seats = seats
        self.rooms = rooms
        self.issued = {}
        self.active = set()

    def tickets(self):
        now = time.monotonic()
        for room, (deadline, tokens) in list(self.issued.items()):
            if now >= deadline and not room.peers:
                for token in tokens:
                    self.seats.pop(token, None)
                self.rooms.remove(room)
                del self.issued[room]
        if len(self.issued) >= 128:
            return None
        room = Room()
        self.rooms.append(room)
        pair = [secrets.token_bytes(32) for _ in range(2)]
        tokens = [raw.hex() for raw in pair]
        self.issued[room] = (now + 240, tokens)
        for i, token in enumerate(tokens):
            self.seats[token] = (room, i)
        return pair

    async def lookup(self, req):
        if ("Origin" in req.headers or req.query_string or time.monotonic() >= self.expires
                or not secrets.compare_digest(req.headers.get("Authorization", "").encode(),
                                               ("Bearer " + self.token).encode())):
            raise web.HTTPUnauthorized()
        if len(self.active) >= 128:
            raise web.HTTPServiceUnavailable()
        ws = web.WebSocketResponse(heartbeat=20, compress=False, max_msg_size=2000)
        self.active.add(ws)
        own = None
        try:
            await ws.prepare(req)
            first = await ws.receive(timeout=10)
            if first.type != WSMsgType.BINARY or len(first.data) not in (1984, 1996):
                return ws
            key = first.data[-1984:]
            own = hashlib.sha256(key).hexdigest()[:12]
            target = first.data[:-1984]
            if not target:
                if own in self.waiting:
                    await ws.send_str("BUSY")
                    return ws
                self.waiting[own] = (ws, key)
                await ws.send_str("WAIT")
                await ws.receive(timeout=180)
            else:
                if not re.fullmatch(b"[a-f0-9]{12}", target) or own.encode() == target:
                    return ws
                other = self.waiting.pop(target.decode("ascii"), None)
                if not other or other[0].closed:
                    await ws.send_str("OFFLINE")
                    return ws
                host, host_key = other
                try:
                    pair = self.tickets()
                    if pair:
                        await host.send_bytes(pair[0] + key)
                        await ws.send_bytes(pair[1] + host_key)
                finally:
                    await host.close()
        except (ConnectionError, asyncio.TimeoutError):
            pass
        finally:
            self.active.discard(ws)
            if self.waiting.get(own, (None,))[0] is ws:
                del self.waiting[own]
            if ws.prepared:
                await ws.close()
        return ws


def server(keys, ttl=3600, directory_key=None):
    seats = {}
    rooms = []
    expires = time.monotonic() + ttl
    for pair in keys:
        room = Room()
        rooms.append(room)
        for i, token in enumerate(pair):
            if token in seats or not re.fullmatch("[0-9a-f]{64}", token):
                raise ValueError("Invalid credential")
            seats[token] = (room, i)

    directory = Directory(directory_key, expires, seats, rooms) if directory_key else None

    async def connect(req):
        if "Origin" in req.headers or req.query_string:
            raise web.HTTPForbidden()
        auth = req.headers.get("Authorization", "")
        if not re.fullmatch("Bearer [0-9a-f]{64}", auth) or time.monotonic() >= expires:
            raise web.HTTPUnauthorized()
        seat = seats.get(auth[7:])
        if seat is None:
            raise web.HTTPUnauthorized()
        if directory and seat[0] in directory.issued:
            if time.monotonic() >= directory.issued[seat[0]][0]:
                raise web.HTTPUnauthorized()
            if not web.WebSocketResponse().can_prepare(req).ok:
                raise web.HTTPBadRequest()
            seats.pop(auth[7:])
        return await seat[0].enter(req, seat[1])

    async def shutdown(app):
        if directory:
            await asyncio.gather(*(ws.close() for ws in tuple(directory.active)), return_exceptions=True)
        await asyncio.gather(*(ws.close(code=1001) for room in rooms
                               for ws in tuple(room.peers.values())), return_exceptions=True)

    app = web.Application(client_max_size=1024)
    app.router.add_get("/pqch", connect, allow_head=False)
    if directory:
        app.router.add_get("/lookup", directory.lookup, allow_head=False)
    app.on_shutdown.append(shutdown)
    return app


async def address(proc):
    while True:
        line = await proc.stderr.readline()
        if not line:
            raise RuntimeError("Tunnel ochilmadi. Internet va cloudflared sozlamalarini tekshiring.")
        match = re.search(rb"https://([a-z0-9-]+\.trycloudflare\.com)\b", line)
        if match:
            return match[1].decode("ascii")


async def drain(proc):
    while await proc.stderr.read(8192):
        pass
    await proc.wait()
    raise RuntimeError("Tunnel yopildi. Serverni qayta ishga tushiring.")


async def run(args):
    keys = [(secrets.token_hex(32), secrets.token_hex(32)) for _ in range(args.rooms)]
    access = secrets.token_hex(32)
    runner = web.AppRunner(server(keys, directory_key=access), access_log=None)
    await runner.setup()
    proc = None
    try:
        await web.TCPSite(runner, "127.0.0.1", args.port).start()
        port = runner.addresses[0][1]
        host = args.host
        if not host:
            binary = shutil.which("cloudflared")
            if not binary:
                raise RuntimeError("cloudflared topilmadi. start-internet.sh orqali ishga tushiring.")
            print("Internetga ulanmoqda…", flush=True)
            proc = await asyncio.create_subprocess_exec(binary, "tunnel", "--no-autoupdate",
                "--url", f"http://127.0.0.1:{port}",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
            host = await asyncio.wait_for(address(proc), 60)
        print("ID serveri • Birinchi telefonga quyidagi bitta qatorni kiriting.")
        print(f"PQCN1|{host}|{access}")
        print("Ikkinchi telefon taklif QR kodini skanerlaydi yoki taklif matnini oladi.")
        print("ID bilan ulanishda ikkala telefon ham bir xil server kodini ishlatadi.")
        print("Amal qilish muddati 1 soat. Kodlarni faqat ishonchli kishiga yuboring.")
        for n, pair in enumerate(keys, 1):
            print(f"\nSuhbat {n}")
            for label, key in zip("AB", pair):
                print(f"{label} telefoni\nPQCN1|{host}|{key}")
        print("\nOynani ochiq qoldiring. To‘xtatish uchun Ctrl+C.", flush=True)
        try:
            await asyncio.wait_for(drain(proc) if proc else asyncio.Event().wait(), 3600)
        except asyncio.TimeoutError:
            print("Sinov tugadi. Yangi kodlar uchun qayta ishga tushiring.")
    finally:
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rooms", type=int, default=0, choices=range(0, 65), metavar="1..64")
    parser.add_argument("--host", help="Public DNS name of an existing HTTPS reverse proxy")
    parser.add_argument("--port", type=int, default=0)
    opts = parser.parse_args()
    if opts.host and (not 1024 <= opts.port <= 65535 or len(opts.host) > 128 or not re.fullmatch(
            r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", opts.host)):
        parser.error("Use --host relay.example.org --port 8768")
    try:
        asyncio.run(run(opts))
    except KeyboardInterrupt:
        pass
    except asyncio.TimeoutError:
        raise SystemExit("Tunnel kutish vaqti tugadi.")
    except (OSError, RuntimeError) as exc:
        raise SystemExit(str(exc))
