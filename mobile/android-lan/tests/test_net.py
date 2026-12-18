import asyncio
import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from aiohttp import WSServerHandshakeError, WSMsgType
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pqc_net import server

KEYS = [str(i)*64 for i in range(4)]


class NetTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = TestClient(TestServer(server([KEYS[:2], KEYS[2:]])))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def connect(self, i, **kwargs):
        return await self.client.ws_connect('/pqch', headers={'Authorization':'Bearer '+KEYS[i]}, **kwargs)

    async def pair(self, i):
        a = await self.connect(i)
        self.assertEqual(await a.receive_str(timeout=2), 'WAIT')
        b = await self.connect(i+1)
        self.assertEqual(await a.receive_str(timeout=2), 'READY')
        self.assertEqual(await b.receive_str(timeout=2), 'READY')
        return a, b

    async def test_admission(self):
        with self.assertRaises(WSServerHandshakeError) as err:
            await self.client.ws_connect('/pqch')
        self.assertEqual(err.exception.status, 401)
        with self.assertRaises(WSServerHandshakeError) as err:
            await self.connect(1, origin="https://example.org")
        self.assertEqual(err.exception.status, 403)
        a = await self.connect(0)
        await a.receive_str(timeout=2)
        with self.assertRaises(WSServerHandshakeError) as err:
            await self.connect(0)
        self.assertEqual(err.exception.status, 409)
        await a.close()

    async def test_room_isolation_and_reconnect(self):
        a, b = await self.pair(0)
        c, d = await self.pair(2)
        frame = b'PQCM'+bytes([1,1])+bytes(40)+(1).to_bytes(4,'big')+bytes(16)
        await a.send_bytes(frame+b'A')
        await c.send_bytes(frame+b'C')
        self.assertEqual(await b.receive_bytes(timeout=2), frame+b'A')
        self.assertEqual(await d.receive_bytes(timeout=2), frame+b'C')
        await b.close()
        self.assertEqual((await a.receive(timeout=2)).type, WSMsgType.CLOSE)
        await d.send_bytes(frame+b'D')
        self.assertEqual(await c.receive_bytes(timeout=2), frame+b'D')
        x, y = await self.pair(0)
        await x.send_str('READY')
        self.assertEqual((await y.receive(timeout=2)).type, WSMsgType.CLOSE)

    async def test_expired(self):
        async with TestClient(TestServer(server([KEYS[:2]], ttl=-1))) as client:
            with self.assertRaises(WSServerHandshakeError) as err:
                await client.ws_connect('/pqch', headers={'Authorization':'Bearer '+KEYS[0]})
            self.assertEqual(err.exception.status, 401)


if __name__ == '__main__':
    import unittest
    unittest.main()
