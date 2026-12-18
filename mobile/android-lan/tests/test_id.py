import hashlib
import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pqc_net import server

def ident(key):
    return hashlib.sha256(key).hexdigest()[:12].encode()

class IdTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = TestClient(TestServer(server([], directory_key='f'*64)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def open(self, data):
        ws = await self.client.ws_connect('/lookup',headers={'Authorization':'Bearer '+'f'*64})
        await ws.send_bytes(data)
        return ws

    async def test_id_to_chat(self):
        a, b = b'A'*1984, b'B'*1984
        host = await self.open(a)
        self.assertEqual(await host.receive_str(timeout=2),'WAIT')
        dup = await self.open(a)
        self.assertEqual(await dup.receive_str(timeout=2),'BUSY')
        join = await self.open(ident(a)+b)
        x = await host.receive_bytes(timeout=2)
        y = await join.receive_bytes(timeout=2)
        self.assertEqual(x[32:],b)
        self.assertEqual(y[32:],a)
        self.assertNotEqual(x[:32],y[:32])
        async def enter(data):
            return await self.client.ws_connect('/pqch',headers={'Authorization':'Bearer '+data[:32].hex()})
        first = await enter(x)
        self.assertEqual(await first.receive_str(timeout=2),'WAIT')
        second = await enter(y)
        for ws in first, second:
            self.assertEqual(await ws.receive_str(timeout=2),'READY')
        with self.assertRaises(WSServerHandshakeError):
            await enter(x)
        await first.close()
        await second.close()
        for ws in host,join,dup:
            await ws.close()

    async def test_unknown_and_unauthorized(self):
        with self.assertRaises(WSServerHandshakeError):
            await self.client.ws_connect('/lookup')
        ws = await self.open(b'0'*12 + b'x'*1984)
        self.assertEqual(await ws.receive_str(timeout=2),'OFFLINE')
        await ws.close()

if __name__ == '__main__':
    import unittest
    unittest.main()
