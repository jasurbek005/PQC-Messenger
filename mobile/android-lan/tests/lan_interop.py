"""Run the Kotlin command passed as argv against an ephemeral loopback relay."""
import asyncio
import secrets
import sys
import tempfile
from pathlib import Path
from aiohttp import ClientSession, Fingerprint, WSServerHandshakeError, WSMsgType, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pqc_lan import identity, relay


async def main(folder):
    host = "127.0.0.1"
    ctx, pin = identity(folder, host)
    token = secrets.token_hex(16)
    runner = web.AppRunner(relay(token, True), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, host, 0, ssl_context=ctx).start()
        port = runner.addresses[0][1]
        url = f"wss://{host}:{port}/pqch"
        code = f"PQCH1|{host}|{port}|{pin}|{token}"
        async with ClientSession() as client:
            async def connect(key):
                return await client.ws_connect(url, ssl=Fingerprint(bytes.fromhex(pin)),
                                               headers={"Authorization": "Bearer "+key})

            async def rejected(key, status):
                try:
                    await connect(key)
                except WSServerHandshakeError as e:
                    assert e.status == status
                else:
                    raise AssertionError("unexpected admission")

            await rejected("wrong", 401)
            ws = await connect(token)
            assert await ws.receive_str() == "WAIT"
            await ws.send_str("READY")
            assert (await ws.receive()).type == WSMsgType.CLOSE
            await ws.close()
            proc = await asyncio.create_subprocess_exec(*sys.argv[1:], stdin=asyncio.subprocess.PIPE)
            try:
                await asyncio.wait_for(proc.communicate((code+"\n").encode()), 40)
                assert proc.returncode == 0
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            await rejected(token, 409)
            print("PASS bearer, control rejection and single pairing")
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(main(Path(tmp)))
