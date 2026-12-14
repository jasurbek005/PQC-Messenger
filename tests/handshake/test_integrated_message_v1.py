"""Local encrypted packets over two protected SQLite stores, synthetic handshake."""
from contextlib import contextmanager
from dataclasses import replace
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from integrated_initiator_v1 import InitiatorCoordinator
from integrated_responder_v1 import ResponderCoordinator
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore
from integrated_message_v1 import HEADER, MAX_BODY, MessageRejected
from test_integrated_key_protection_v1 import opened
from test_integrated_managed_coordinator_v1 import I, R, LoopbackAdapter


@contextmanager
def channel(mode="WAL"):
    def create(writer, auth, peer):
        txn = writer.begin_write()
        txn.enroll_peer(peer)
        txn.commit()
        return ManagedCoordinatorStore(writer, authority=auth)

    with tempfile.TemporaryDirectory() as x, tempfile.TemporaryDirectory() as y, \
            opened(x, create=True, mode=mode) as (a, aa, da, _), \
            opened(y, b"y"*32, True, mode) as (b, ab, db, _):
        left, right = create(a, aa, R), create(b, ab, I)
        initiator = InitiatorCoordinator(left, LoopbackAdapter(), I, I, lambda: 1)
        responder = ResponderCoordinator(right, LoopbackAdapter(), R, R, lambda: 1)
        _, ih = initiator.start(R)
        _, rh = responder.receive_m1(next(iter(initiator._candidates.values())).frame)
        initiator.receive_m2(ih, next(iter(responder._candidates.values())).frame)
        responder.receive_m3(rh, next(iter(initiator._m3_candidates.values())).frame)
        frame = next(iter(responder._m4_candidates.values()))[1].frame
        if responder.install_staged(rh) != "ESTABLISHED":
            raise AssertionError("Responder failed")
        if initiator.receive_m4(ih, frame) != "ESTABLISHED":
            raise AssertionError("Initiator failed")
        yield left, ih, right, rh, a, da, db


class MessageTests(unittest.TestCase):
    def test_bidirectional_utf8_and_binary(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), channel(mode) as (a, i, b, r, _, da, db):
                for n, body in enumerate(("Salom, do‘stim! 🔐".encode(), bytes(range(256)), b"x"*MAX_BODY)):
                    p, q = a.encrypt_message(i, body), b.encrypt_message(r, body)
                    self.assertNotEqual(p, q)
                    self.assertNotIn(body, p)
                    self.assertEqual(HEADER.unpack_from(p)[4], n)
                    self.assertEqual(b.decrypt_message(r, p), body)
                    self.assertEqual(a.decrypt_message(i, q), body)
                for raw in (da, db):
                    self.assertEqual(raw.execute("SELECT next_counter FROM outgoing").fetchone(), (3,))
                    self.assertEqual(raw.execute("SELECT last_counter FROM incoming").fetchone(), (2,))

    def test_tamper_reflection_and_replay(self):
        with channel() as (a, i, b, r, _, _, db):
            packet = a.encrypt_message(i, b"hello")
            for offset in range(len(packet)):
                bad = packet[:offset] + bytes([packet[offset] ^ 1]) + packet[offset+1:]
                with self.assertRaises(MessageRejected):
                    b.decrypt_message(r, bad)
            with self.assertRaises(MessageRejected):
                a.decrypt_message(i, packet)
            self.assertEqual(db.execute("SELECT last_counter FROM incoming").fetchone(), (None,))
            self.assertEqual(b.decrypt_message(r, packet), b"hello")
            with self.assertRaises(MessageRejected):
                b.decrypt_message(r, packet)

    def test_failed_encryption_burns_counter_and_gap_is_allowed(self):
        with channel() as (a, i, b, r, _, da, _):
            old = a.encrypt_message(i, b"old")
            with patch("integrated_message_v1._seal", side_effect=RuntimeError("fault")):
                with self.assertRaises(RuntimeError):
                    a.encrypt_message(i, b"lost")
            self.assertEqual(da.execute("SELECT next_counter FROM outgoing").fetchone(), (2,))
            new = a.encrypt_message(i, b"new")
            self.assertEqual(HEADER.unpack_from(new)[4], 2)
            self.assertEqual(b.decrypt_message(r, new), b"new")
            with self.assertRaises(MessageRejected):
                b.decrypt_message(r, old)

    def test_failed_receive_update_releases_no_plaintext(self):
        with channel() as (a, i, b, r, _, _, db):
            packet = a.encrypt_message(i, b"retry")

            def deny(action, name, column, database, source):
                if action == sqlite3.SQLITE_UPDATE and name == "incoming":
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            db.set_authorizer(deny)
            try:
                with self.assertRaises(sqlite3.DatabaseError):
                    b.decrypt_message(r, packet)
            finally:
                db.set_authorizer(None)
            self.assertEqual(db.execute("SELECT last_counter FROM incoming").fetchone(), (None,))
            self.assertEqual(b.decrypt_message(r, packet), b"retry")

    def test_handle_limits_rollback_and_revocation(self):
        with channel() as (a, i, b, r, writer, da, _):
            for bad in (b"", bytearray(b"a"), b"x"*(MAX_BODY+1)):
                with self.assertRaises(MessageRejected):
                    a.encrypt_message(i, bad)
            with self.assertRaises(MessageRejected):
                a.encrypt_message(replace(i), b"x")
            with patch("integrated_message_v1.LIMIT", 1):
                a.encrypt_message(i, b"first")
                with self.assertRaises(MessageRejected):
                    a.encrypt_message(i, b"exhausted")
            da.execute("UPDATE outgoing SET next_counter=0").close()
            with self.assertRaises(MessageRejected):
                a.encrypt_message(i, b"rollback")
            da.execute("UPDATE outgoing SET next_counter=1").close()
            packet = b.encrypt_message(r, b"late")
            txn = writer.begin_write()
            txn.revoke_peer(R)
            txn.commit()
            with self.assertRaises(MessageRejected):
                a.decrypt_message(i, packet)
            with self.assertRaises(MessageRejected):
                a.encrypt_message(i, b"revoked")
            b.close_traffic(r)
            with self.assertRaises(MessageRejected):
                b.encrypt_message(r, b"closed")
