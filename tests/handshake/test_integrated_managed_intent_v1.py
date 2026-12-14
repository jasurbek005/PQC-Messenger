import unittest
from dataclasses import replace

from integrated_activation_v1 import ACTIVATION_SCHEMA, InstallationBinding
from integrated_managed_connection_v1 import ManagedWriteTransaction
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import INTENT_SCHEMA, SchemaVerificationError
from integrated_v1 import Role
from test_integrated_managed_replay_reservation_v1 import context
from test_integrated_managed_schema_init_v1 import setup_pair


def binding(n=1):
    return InstallationBinding(context(1, n), bytes([n])*32, bytes([n])*64, 1, 1)


class ManagedIntentTests(unittest.TestCase):
    def test_upgrade_rollback_retry_and_abort_guard(self):
        self.assertEqual(INTENT_SCHEMA, ACTIVATION_SCHEMA.split(";")[0].strip().replace(
            "IF NOT EXISTS ", ""))
        for mode in ("DELETE", "WAL"):
            for role in Role:
                with self.subTest(mode=mode, role=role), setup_pair(mode) as (writer, db, auth):
                    item = replace(binding(), context=replace(binding().context, role=role))
                    ctx = item.context
                    opts = dict(authority=auth, journal_mode=mode)
                    writer.initialize_schema(**opts)
                    txn = writer.begin_write()
                    txn.enroll_peer(ctx.peer_identity)
                    self.assertEqual(txn.reserve(ctx, 1), "RESERVED")
                    with self.assertRaises(SchemaVerificationError):
                        txn.prepare_intent(item)
                    txn.commit()
                    self.assertTrue(writer.initialize_schema(**opts, with_intent=True))
                    self.assertFalse(writer.initialize_schema(**opts, with_intent=True))
                    txn = writer.begin_write()
                    self.assertEqual(txn.prepare_intent(item), "PREPARED")
                    self.assertEqual(txn.abort_reservation(ctx, 1), "RECOVERY_REQUIRED")
                    txn.rollback()
                    txn = writer.begin_write()
                    self.assertEqual(txn.prepare_intent(item), "PREPARED")
                    txn.commit()
                    self.assertEqual(db.execute("SELECT sid,fence,state FROM intent").fetchall(),
                                     [(item.sid, 0, "PENDING")])
                    txn = writer.begin_write()
                    self.assertEqual(txn.prepare_intent(item), "ALREADY_PREPARED")
                    self.assertEqual(txn.abort_reservation(ctx, 1), "RECOVERY_REQUIRED")
                    self.assertEqual(txn.replay_state(ctx), "RESERVED")
                    self.assertEqual(txn.pending_count(), 1)
                    txn.rollback()

    def test_conflict_trust_and_unrelated_abort(self):
        with setup_pair("WAL") as (writer, _, auth):
            writer.initialize_schema(authority=auth, journal_mode="WAL", with_intent=True)
            a, b = binding(), binding(2)
            txn = writer.begin_write()
            self.assertEqual(txn.prepare_intent(a), "UNTRUSTED")
            txn.enroll_peer(a.context.peer_identity)
            self.assertEqual(txn.prepare_intent(a), "INVALID_RESERVATION")
            for item in (a, b):
                self.assertEqual(txn.reserve(item.context, 1), "RESERVED")
            self.assertEqual(txn.prepare_intent(a), "PREPARED")
            for bad in (replace(a, generation=2), replace(b, th5=a.th5),
                        replace(b, installation_id=a.installation_id)):
                self.assertEqual(txn.prepare_intent(bad), "CONFLICT")
            self.assertEqual(txn.abort_reservation(b.context, 1), "ABORTED")
            self.assertEqual(txn.prepare_intent(b), "INVALID_RESERVATION")
            txn.revoke_peer(a.context.peer_identity)
            self.assertEqual(txn.prepare_intent(a), "UNTRUSTED")
            txn.rollback()

    def test_invalid_binding_and_unverified_schema(self):
        with setup_pair("DELETE") as (writer, db, auth):
            writer.initialize_schema(authority=auth, journal_mode="DELETE")
            db.execute("CREATE TABLE intent(replay_key BLOB)").close()
            txn = writer.begin_write()
            with self.assertRaises(ValueError):
                txn.prepare_intent(binding().context)
            with self.assertRaises(OwnershipInvalid):
                ManagedWriteTransaction(writer).prepare_intent(binding())
            with self.assertRaises(SchemaVerificationError):
                txn.prepare_intent(binding())
            txn.rollback()
            with self.assertRaises(OwnershipInvalid):
                txn.prepare_intent(binding())
