import sqlite3
import unittest
from dataclasses import replace

from integrated_activation_v1 import ACTIVATION_SCHEMA
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SESSION_SCHEMA, SchemaVerificationError
from integrated_v1 import CACHE_TTL_MS, Role
from reference_v1 import header
from test_integrated_managed_intent_v1 import binding
from test_integrated_managed_schema_init_v1 import setup_pair


def prepare(writer, auth, mode, role):
    item = replace(binding(), context=replace(binding().context, role=role))
    writer.initialize_schema(authority=auth, journal_mode=mode, with_intent=True)
    txn = writer.begin_write()
    txn.enroll_peer(item.context.peer_identity)
    assert txn.reserve(item.context, 1) == "RESERVED"
    assert txn.prepare_intent(item) == "PREPARED"
    txn.commit()
    txn = writer.begin_write()
    assert txn.acquire_fence(item) == 1
    txn.commit()
    args = dict(binding=item, fence=1, wrapped=bytes(94), now_ms=10, deadline_ms=20,
                authority=auth)
    if role is Role.RESPONDER:
        for n in (3, 4):
            args[f"m{n}"] = header(n) + item.context.handshake_id + bytes(32)
    return args


class ManagedInstallTests(unittest.TestCase):
    def test_upgrade_install_repeat_and_revoke(self):
        self.assertEqual(SESSION_SCHEMA, tuple(
            sql.strip().replace("IF NOT EXISTS ", "") for sql in ACTIVATION_SCHEMA.split(";")[1:-1]
        ))
        for mode in ("DELETE", "WAL"):
            for role in Role:
                with self.subTest(mode=mode, role=role), setup_pair(mode) as (writer, db, auth):
                    args = prepare(writer, auth, mode, role)
                    item = args["binding"]
                    with self.assertRaises(SchemaVerificationError):
                        writer.install_session(**args)
                    options = dict(authority=auth, journal_mode=mode, with_sessions=True)
                    self.assertTrue(writer.initialize_schema(**options))
                    self.assertFalse(writer.initialize_schema(**options))
                    self.assertEqual(writer.install_session(**args), "DURABLE")
                    self.assertEqual(writer.install_session(**args), "INVALID_INTENT_STATE")
                    self.assertEqual(db.execute("SELECT * FROM session").fetchall(), [
                        (item.sid, item.replay_key, item.context.peer_identity, 1,
                         int(role), item.th5, "ACTIVE")])
                    for table, value in (("wrapped_keys", bytes(94)), ("incoming", None),
                                         ("outgoing", 0)):
                        self.assertEqual(db.execute(f"SELECT * FROM {table}").fetchall(),
                                         [(item.sid, value)])
                    cache = [] if role is Role.INITIATOR else [
                        (item.sid, args["m3"], args["m4"], 10 + CACHE_TTL_MS)]
                    self.assertEqual(db.execute("SELECT * FROM completion").fetchall(), cache)
                    self.assertEqual(db.execute("SELECT state FROM intent").fetchone(), ("COMMITTED",))
                    txn = writer.begin_write()
                    self.assertEqual(txn.replay_state(item.context), "CONSUMED")
                    self.assertEqual(txn.pending_count(), 0)
                    self.assertTrue(txn.revoke_peer(item.context.peer_identity))
                    txn.commit()
                    self.assertEqual(db.execute("SELECT state FROM session").fetchone(), ("REVOKED",))

    def test_failure_at_each_write_rolls_back_and_allows_retry(self):
        tables = ("session", "wrapped_keys", "outgoing", "incoming", "completion")
        for mode in ("DELETE", "WAL"):
            with setup_pair(mode) as (writer, db, auth):
                args = prepare(writer, auth, mode, Role.RESPONDER)
                writer.initialize_schema(authority=auth, journal_mode=mode, with_sessions=True)
                raw = writer._ManagedConnection__connection
                for target in (*tables, "replay", "intent"):
                    def deny(action, name, column, database, source):
                        if name == target and action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE):
                            return sqlite3.SQLITE_DENY
                        return sqlite3.SQLITE_OK

                    with self.subTest(mode=mode, target=target):
                        raw.set_authorizer(deny)
                        try:
                            with self.assertRaises(sqlite3.DatabaseError):
                                writer.install_session(**args)
                        finally:
                            raw.set_authorizer(None)
                        self.assertFalse(raw.in_transaction)
                        for table in tables:
                            self.assertEqual(db.execute(f"SELECT * FROM {table}").fetchall(), [])
                        self.assertEqual(db.execute("SELECT state FROM replay").fetchone(), ("RESERVED",))
                        self.assertEqual(db.execute("SELECT state,fence FROM intent").fetchone(),
                                         ("PENDING", 1))
                self.assertEqual(writer.install_session(**args), "DURABLE")

    def test_rejections_and_revoked_peer(self):
        with setup_pair("WAL") as (writer, db, auth):
            writer.initialize_schema(authority=auth, journal_mode="WAL", with_sessions=True)
            args = prepare(writer, auth, "WAL", Role.INITIATOR)
            item = args["binding"]
            for change in (dict(fence=True), dict(wrapped=bytes(93)), dict(m3=bytes(76))):
                with self.assertRaises(ValueError):
                    writer.install_session(**(args | change))
            with self.assertRaises(OwnershipInvalid):
                writer.install_session(**(args | dict(authority=object())))
            for change, expected in ((dict(fence=2), "STALE_FENCE"), (dict(now_ms=20), "EXPIRED"),
                                     (dict(binding=replace(item, generation=2)), "INVALID_INTENT")):
                self.assertEqual(writer.install_session(**(args | change)), expected)
            txn = writer.begin_write()
            txn.revoke_peer(item.context.peer_identity)
            txn.commit()
            self.assertEqual(writer.install_session(**args), "UNTRUSTED")
            self.assertEqual(db.execute("SELECT * FROM session").fetchall(), [])

    def test_responder_validation_and_cache_limit(self):
        from unittest.mock import patch
        from integrated_v1 import MAX_REVISION

        with setup_pair("DELETE") as (writer, db, auth):
            args = prepare(writer, auth, "DELETE", Role.RESPONDER)
            writer.initialize_schema(authority=auth, journal_mode="DELETE", with_sessions=True)
            for change in (dict(m3=None), dict(m4=args["m3"]),
                           dict(m3=header(3) + b"x"*64)):
                with self.assertRaises(ValueError):
                    writer.install_session(**(args | change))
            late = args | dict(now_ms=MAX_REVISION-1, deadline_ms=MAX_REVISION)
            self.assertEqual(writer.install_session(**late), "EXPIRED")
            with patch("integrated_managed_install_v1.CACHE_LIMIT", 0):
                self.assertEqual(writer.install_session(**args), "CACHE_LIMIT")
            db.execute("UPDATE replay SET state='RECOVERY'").close()
            self.assertEqual(writer.install_session(**args), "INVALID_RESERVATION")
            self.assertEqual(db.execute("SELECT * FROM session").fetchall(), [])
            writer.close()
            from integrated_managed_connection_v1 import ManagedConnectionError
            with self.assertRaises(ManagedConnectionError):
                writer.install_session(**late)
