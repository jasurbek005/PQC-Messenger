"""One rendezvous process. PostgreSQL commits before success frames."""
import asyncio
import hashlib
import os
import re
import secrets
import time
from collections import Counter
from contextlib import suppress
from ipaddress import ip_network

import asyncpg
from aiohttp import web, WSMsgType
from pqc_net import server

ACCESS = os.environ["ACCESS"]
if not re.fullmatch("13feed00[0-9a-f]{56}", ACCESS):
    raise ValueError("Missing private relay invite")
OK, FULL, UNKNOWN = bytes([0]), bytes([1]), bytes([2])
schema = """
CREATE TABLE IF NOT EXISTS boxes (
 reader bytea PRIMARY KEY, writer bytea UNIQUE NOT NULL,
 CHECK(octet_length(reader)=32 AND octet_length(writer)=32 AND reader<>writer)
);
CREATE TABLE IF NOT EXISTS queue (
 slot bigserial PRIMARY KEY,
 box bytea NOT NULL REFERENCES boxes(reader),
 mid bytea NOT NULL CHECK(octet_length(mid)=16),
 payload bytea CHECK(octet_length(payload) BETWEEN 29 AND 4124),
 digest bytea NOT NULL,
 created timestamptz NOT NULL DEFAULT now(),
 UNIQUE(box,mid)
);
ALTER TABLE queue ADD COLUMN IF NOT EXISTS proof bytea;
ALTER TABLE queue ADD COLUMN IF NOT EXISTS stage smallint NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS receipts ON queue(box,slot) WHERE proof IS NOT NULL;
CREATE INDEX IF NOT EXISTS pending ON queue(box,slot) WHERE payload IS NOT NULL;
CREATE INDEX IF NOT EXISTS expires ON queue(created);
"""

def digest(data):
    return hashlib.sha256(data).digest()


class Limits:
    def __init__(self):
        self.window = -1
        self.counts = Counter()
        self.active = Counter()

    def allow(self, key, cap):
        now = int(time.monotonic() // 60)
        if now != self.window:
            self.window = now
            self.counts.clear()
        if key not in self.counts and len(self.counts) >= 20000:
            return False
        self.counts[key] += 1
        return self.counts[key] <= cap

    async def guard(self, request, handler):
        # Caddy replaces this header. The app has no published port.
        addr = request.headers.get("X-Real-IP", "")
        try:
            ip = str(ip_network(addr + ("/64" if ":" in addr else "/32"), strict=False))
        except ValueError:
            raise web.HTTPForbidden()
        if ("Origin" in request.headers or request.query_string or
                request.headers.get("Upgrade", "").lower() != "websocket"):
            raise web.HTTPForbidden()
        if not self.allow(ip, 80) or self.active[ip] >= 20 or sum(self.active.values()) >= 512:
            raise web.HTTPTooManyRequests()
        self.active[ip] += 1
        request["network"] = ip
        try:
            return await handler(request)
        finally:
            self.active[ip] -= 1
            if not self.active[ip]:
                del self.active[ip]


limits = Limits()


async def register(db, reader, writer, ip):
    current = await db.fetchval("SELECT writer FROM boxes WHERE reader=$1", reader)
    if current is None:
        if not limits.allow(("new", ip), 30):
            return False
        async with db.transaction():
            await db.execute("SELECT pg_advisory_xact_lock(13001)")
            if await db.fetchval("SELECT count(*) FROM boxes") >= 5000:
                return False
            await db.execute("INSERT INTO boxes VALUES($1,$2) ON CONFLICT DO NOTHING", reader, writer)
            current = await db.fetchval("SELECT writer FROM boxes WHERE reader=$1", reader)
    return current == writer


async def put(db, data):
    writer, mid, payload = digest(data[1:33]), data[33:49], data[49:]
    if not limits.allow(("put", writer), 120):
        return FULL
    async with db.transaction():
        box = await db.fetchval("SELECT reader FROM boxes WHERE writer=$1 FOR UPDATE", writer)
        if not box:
            return UNKNOWN
        prior = await db.fetchval("SELECT digest FROM queue WHERE box=$1 AND mid=$2", box, mid)
        if prior:
            return OK if prior == digest(payload) else UNKNOWN
        count = await db.fetchval("""SELECT count(*) FROM queue WHERE box=$1
            AND (payload IS NOT NULL OR created > now()-interval '1 day')""", box)
        if count >= 500 or await db.fetchval(
                "SELECT count(*) FROM queue WHERE box=$1 AND payload IS NOT NULL", box) >= 200:
            return FULL
        await db.execute("INSERT INTO queue(box,mid,payload,digest) VALUES($1,$2,$3,$4)",
                         box, mid, payload, digest(payload))
    return OK


async def mail(req):
    if not secrets.compare_digest(req.headers.get("Authorization", "").encode(), ("Bearer " + ACCESS).encode()):
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=25, compress=False, max_msg_size=4173)
    await ws.prepare(req)
    sockets.add(ws)
    reader = None
    ip = req["network"]
    try:
        while True:
            event = await ws.receive(timeout=40 if reader else 10)
            if event.type != WSMsgType.BINARY or not limits.allow(("frames", ip), 2400):
                break
            data = event.data
            async with req.app["pool"].acquire(timeout=5) as db:
                if reader is None:
                    if len(data) != 65 or data[0] != 1:
                        break
                    reader = digest(data[1:33])
                    if reader == data[33:] or not await register(db, reader, data[33:], ip):
                        break
                    result = OK
                elif not limits.allow(("read", reader), 600):
                    break
                elif 78 <= len(data) <= 4173 and data[0] == 2:
                    result = await put(db, data)
                elif data == bytes([3]):
                    row = await db.fetchrow("""SELECT mid,payload FROM queue WHERE box=$1
                      AND payload IS NOT NULL AND created > now()-interval '7 days'
                      ORDER BY slot LIMIT 1""", reader)
                    result = bytes([3]) + row["mid"] + row["payload"] if row else OK
                elif len(data) == 78 and data[0] in (4, 5):
                    # Only the reader can remove a payload. Late delivery ACKs
                    # cannot replace a read receipt. Retain stage after pickup.
                    await db.execute("""UPDATE queue SET payload=NULL,proof=$4,stage=$5
                        WHERE box=$1 AND mid=$2 AND digest=$3 AND stage < $5
                        AND created > now()-interval '7 days'""",
                        reader, data[1:17], data[17:49], data[49:], data[0]-3)
                    result = OK
                elif len(data) == 33 and data[0] == 6:
                    row = await db.fetchrow("""SELECT mid,digest,proof FROM queue
                        WHERE box=(SELECT reader FROM boxes WHERE writer=$1)
                        AND proof IS NOT NULL AND created > now()-interval '7 days'
                        ORDER BY slot LIMIT 1""", digest(data[1:]))
                    result = bytes([6])+row["mid"]+row["digest"]+row["proof"] if row else OK
                elif len(data) == 78 and data[0] == 7:
                    # Compare the exact proof in case a read superseded delivery.
                    await db.execute("""UPDATE queue SET proof=NULL
                        WHERE box=(SELECT reader FROM boxes WHERE writer=$1)
                        AND mid=$2 AND proof=$3""", digest(data[1:33]), data[33:49], data[49:])
                    result = OK
                elif len(data) == 49 and data[0] == 4:
                    await db.execute("""UPDATE queue SET payload=NULL
                       WHERE box=$1 AND mid=$2 AND digest=$3""", reader, data[1:17], data[17:])
                    result = OK
                else:
                    break
            await asyncio.wait_for(ws.send_bytes(result), 10)
    except (ConnectionError, asyncio.TimeoutError, asyncpg.PostgresError):
        pass
    finally:
        sockets.discard(ws)
        await ws.close()
    return ws


sockets = set()


async def expire(pool):
    while True:
        try:
            await pool.execute("DELETE FROM queue WHERE created <= now()-interval '7 days'")
        except (OSError, asyncpg.PostgresError, asyncio.TimeoutError):
            print("Queue cleanup deferred", flush=True)
        await asyncio.sleep(600)


async def postgres(app):
    async with asyncpg.create_pool(host="db", database="pqc", user="relay",
            password=os.environ["DB_PASSWORD"], min_size=1, max_size=12,
            timeout=8, command_timeout=8) as pool:
        await pool.execute(schema)
        app["pool"] = pool
        worker = asyncio.create_task(expire(pool))
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


async def stop(app):
    await asyncio.gather(*(s.close(code=1001) for s in tuple(sockets)), return_exceptions=True)


@web.middleware
async def guard(request, handler):
    return await limits.guard(request, handler)


app = server([], ttl=float("inf"), directory_key=ACCESS)
app.middlewares.append(guard)
app.cleanup_ctx.append(postgres)
app.router.add_get("/mail", mail, allow_head=False)
app.on_shutdown.append(stop)
web.run_app(app, host="0.0.0.0", port=8080, access_log=None, shutdown_timeout=10)
