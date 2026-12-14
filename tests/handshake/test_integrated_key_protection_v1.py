"""Linux AES-GCM integration. Fixture keys must never be used outside tests."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from integrated_database_ownership_v1 import DatabaseOwnership
from integrated_initiator_v1 import InitiatorCoordinator
from integrated_key_protection_v1 import KeyProtectionError, SessionKeyProtector
from integrated_managed_connection_v1 import ManagedConnection
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore
from integrated_responder_v1 import ResponderCoordinator
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_v1 import Role
from test_integrated_managed_coordinator_v1 import I, R, LoopbackAdapter
from test_integrated_managed_intent_v1 import binding
from test_integrated_managed_install_v1 import prepare


KEK = bytes(range(32))
SEND = b"s" * 32
RECEIVE = b"r" * 32


@contextmanager
def opened(directory, kek=KEK, create=False, mode="DELETE"):
    auth = object()
    owner = DatabaseOwnership(Path(directory) / "db", authority=auth)
    owner.acquire(create=create, authority=auth)
    protector = SessionKeyProtector(kek) if kek is not None else None
    writer = ManagedConnection(owner, authority=auth, key_protector=protector)
    writer.open()
    try:
        raw = writer._ManagedConnection__connection
        if create:
            raw.execute("PRAGMA journal_mode=" + mode).close()
            writer.initialize_schema(authority=auth, journal_mode=mode, with_sessions=True)
        yield writer, auth, raw, protector
    finally:
        writer.close()
        owner.close(authority=auth)


class KeyProtectionTests(unittest.TestCase):
    def test_round_trip_and_every_byte_tampered(self):
        p = SessionKeyProtector(KEK)
        item = binding()
        record = p.wrap(item, SEND, RECEIVE)
        self.assertEqual(len(record), 94)
        self.assertNotIn(SEND, record)
        self.assertNotIn(RECEIVE, record)
        self.assertEqual(p.unwrap(item, record), (SEND, RECEIVE))
        self.assertNotEqual(record[2:14], p.wrap(item, SEND, RECEIVE)[2:14])
        for i in range(94):
            changed = record[:i] + bytes([record[i] ^ 1]) + record[i+1:]
            with self.assertRaises(KeyProtectionError):
                p.unwrap(item, changed)
        with self.assertRaises(ValueError):
            p.unwrap(item, record[:-1])
        with self.assertRaises(ValueError):
            SessionKeyProtector(bytes(16))

    def test_binding_and_wrong_key(self):
        item = binding()
        p = SessionKeyProtector(KEK)
        record = p.wrap(item, SEND, RECEIVE)
        for other in (binding(2), replace(item, generation=2), replace(item, revision=2),
                      replace(item, th5=bytes(64)), replace(item, installation_id=bytes(32)),
                      replace(item, context=replace(item.context, role=Role.RESPONDER)),
                      replace(item, context=replace(item.context, peer_identity=R))):
            with self.assertRaises(KeyProtectionError):
                p.unwrap(other, record)
        with self.assertRaises(KeyProtectionError):
            SessionKeyProtector(bytes(32)).unwrap(item, record)

    def test_protected_restart_and_corruption(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                with opened(tmp, create=True, mode=mode) as (writer, auth, db, p):
                    args = prepare(writer, auth, mode, Role.INITIATOR)
                    item = args["binding"]
                    with self.assertRaises(KeyProtectionError):
                        writer.install_session(**args)
                    self.assertEqual(db.execute("SELECT * FROM session").fetchall(), [])
                    args["wrapped"] = p.wrap(item, SEND, RECEIVE)
                    self.assertEqual(writer.install_session(**args), "DURABLE")
                for kek, error in ((None, SchemaVerificationError), (bytes(32), KeyProtectionError)):
                    with opened(tmp, kek) as (writer, auth, db, _):
                        with self.assertRaises(error):
                            writer.reconcile(item, authority=auth)
                        self.assertFalse(db.in_transaction)
                with opened(tmp) as (writer, auth, db, p):
                    def check():
                        return writer.restart_recovery(item.context.local_identity, authority=auth,
                                                       inspect_keys=(item.replay_key,))[item.replay_key]
                    self.assertEqual(check(), "COMPLETE")
                    db.execute("UPDATE wrapped_keys SET blob=?", (p.wrap(binding(2), SEND, RECEIVE),)).close()
                    self.assertEqual(check(), "CORRUPT")
                    self.assertEqual(writer.reconcile(item, authority=auth), "CORRUPT")
                    self.assertEqual(db.execute("SELECT state FROM replay").fetchone(), ("CONSUMED",))

    def test_no_implicit_upgrade_or_synthetic_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            with opened(tmp, None, True):
                pass
            with opened(tmp) as (writer, auth, db, _):
                with self.assertRaises(SchemaVerificationError):
                    writer.initialize_schema(authority=auth, journal_mode="DELETE", with_sessions=True)
                self.assertEqual(db.execute("SELECT name FROM sqlite_schema WHERE name='key_check'").fetchall(), [])
        with tempfile.TemporaryDirectory() as tmp, opened(tmp, create=True) as (writer, auth, db, _):
            with self.assertRaises(ValueError):
                ManagedCoordinatorStore(writer, authority=auth, wrap_keys=lambda *args: bytes(94))
            db.execute("DELETE FROM key_check").close()
            with self.assertRaises(KeyProtectionError):
                writer.initialize_schema(authority=auth, journal_mode="DELETE", with_sessions=True)
            self.assertEqual(db.execute("SELECT * FROM key_check").fetchall(), [])

    def test_coordinators_use_real_wrapping_with_synthetic_handshake(self):
        def store(writer, auth, peer):
            txn = writer.begin_write()
            txn.enroll_peer(peer)
            txn.commit()
            return ManagedCoordinatorStore(writer, authority=auth)

        with tempfile.TemporaryDirectory() as x, tempfile.TemporaryDirectory() as y, \
                opened(x, create=True) as (a, aa, da, pa), \
                opened(y, b"y"*32, True) as (b, ab, db, pb):
            left = InitiatorCoordinator(store(a, aa, R), LoopbackAdapter(), I, I, lambda: 1)
            right = ResponderCoordinator(store(b, ab, I), LoopbackAdapter(), R, R, lambda: 1)
            _, ih = left.start(R)
            _, rh = right.receive_m1(next(iter(left._candidates.values())).frame)
            self.assertEqual(left.receive_m2(ih, next(iter(right._candidates.values())).frame), "M3_STAGED")
            self.assertEqual(right.receive_m3(rh, next(iter(left._m3_candidates.values())).frame), "M4_STAGED")
            frame = next(iter(right._m4_candidates.values()))[1].frame
            self.assertEqual(right.install_staged(rh), "ESTABLISHED")
            self.assertEqual(left.receive_m4(ih, frame), "ESTABLISHED")
            pairs = []
            for raw, protector, handle in ((da, pa, ih), (db, pb, rh)):
                from integrated_activation_v1 import InstallationBinding
                fields = raw.execute("SELECT installation_id,th5,generation,revision FROM intent").fetchone()
                record = raw.execute("SELECT blob FROM wrapped_keys").fetchone()[0]
                pairs.append(protector.unwrap(InstallationBinding(handle.context, *fields), record))
            self.assertEqual(pairs[0], pairs[1][::-1])
