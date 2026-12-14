"""Synthetic two-party staging. Private candidate access is test instrumentation."""
import unittest

from integrated_initiator_v1 import InitiatorCoordinator
from integrated_responder_v1 import ResponderCoordinator
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore
from integrated_ownership_v1 import OwnershipInvalid
from integrated_schema_policy_v1 import SchemaVerificationError
from integrated_activation_v1 import InstallationBinding
from test_integrated_managed_schema_init_v1 import setup_pair
from test_integrated_responder_v1 import SyntheticAdapter


class LoopbackAdapter(SyntheticAdapter):
    def decapsulate(self, handle, ciphertext):
        if ciphertext != b"C" * 1120:
            raise ValueError("Unexpected synthetic ciphertext")
        return bytes(range(32))


I, R = b"I" * 1984, b"R" * 1984


def ready(writer, auth, mode, peer):
    writer.initialize_schema(authority=auth, journal_mode=mode, with_sessions=True)
    txn = writer.begin_write()
    txn.enroll_peer(peer)
    txn.commit()
    return ManagedCoordinatorStore(writer, authority=auth)


class ManagedCoordinatorTests(unittest.TestCase):
    def test_two_party_staging_and_cancel(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), setup_pair(mode) as (a, _, aa), setup_pair(mode) as (b, _, ab):
                left = ready(a, aa, mode, R)
                right = ready(b, ab, mode, I)
                initiator = InitiatorCoordinator(left, LoopbackAdapter(), I, I, lambda: 1000)
                responder = ResponderCoordinator(right, LoopbackAdapter(), R, R, lambda: 1000)
                status, ih = initiator.start(R)
                self.assertEqual(status, "M1_STAGED")
                first = next(iter(initiator._candidates.values()))
                status, rh = responder.receive_m1(first.frame)
                self.assertEqual(status, "M2_STAGED")
                second = next(iter(responder._candidates.values()))
                self.assertEqual(initiator.receive_m2(ih, second.frame), "M3_STAGED")
                third = next(iter(initiator._m3_candidates.values()))
                self.assertEqual(responder.receive_m3(rh, third.frame), "M4_STAGED")
                self.assertEqual(responder.m4_staged_count(), 1)
                for coord, handle, store, ctx in (
                    (initiator, ih, left, first.context), (responder, rh, right, second.context)
                ):
                    self.assertEqual(coord.pending_count(), 1)
                    self.assertEqual(coord.cancel_staged(handle), "ABORTED")
                    self.assertEqual(coord.pending_count(), 0)
                    self.assertEqual(store.replay_state(ctx), "ABORTED")
                    self.assertEqual(store.reserve(ctx, 1), "DUPLICATE")

    def test_clock_failure_expiry_and_intent_block(self):
        with setup_pair("WAL") as (writer, _, auth):
            store = ready(writer, auth, "WAL", R)
            coord = InitiatorCoordinator(store, LoopbackAdapter(), I, I, lambda: 1)
            status, handle = coord.start(R)
            self.assertEqual(status, "M1_STAGED")
            first = next(iter(coord._candidates.values()))

            def inspect(clock):
                return store.inspect_m1_publication(first.context, 1, first.frame, 10, clock)

            def fail():
                raise RuntimeError("clock failed")

            with self.assertRaisesRegex(RuntimeError, "clock failed"):
                inspect(fail)
            self.assertEqual(inspect(lambda: 10), "EXPIRED")
            self.assertEqual(inspect(lambda: 9), "PREREQUISITES_MET")
            item = InstallationBinding(first.context, bytes(32), bytes(64), 1, 1)
            txn = writer.begin_write()
            self.assertEqual(txn.prepare_intent(item), "PREPARED")
            txn.commit()
            self.assertEqual(inspect(fail), "INTENT_EXISTS")
            self.assertEqual(store.abort_reservation(first.context, 1), "RECOVERY_REQUIRED")
            self.assertEqual(store.replay_state(first.context), "RESERVED")
            txn = writer.begin_write()
            txn.revoke_peer(R)
            txn.commit()
            self.assertEqual(inspect(fail), "UNTRUSTED")

    def test_authority_schema_and_no_legacy_access(self):
        with setup_pair("DELETE") as (writer, _, auth):
            raw = writer._ManagedConnection__connection
            trace = []
            raw.set_trace_callback(trace.append)
            with self.assertRaises(OwnershipInvalid):
                ManagedCoordinatorStore(writer, authority=object())
            self.assertEqual(trace, [])
            writer.initialize_schema(authority=auth, journal_mode="DELETE", with_intent=True)
            with self.assertRaises(SchemaVerificationError):
                ManagedCoordinatorStore(writer, authority=auth)
            store = ready(writer, auth, "DELETE", R)
            for call in (store.connect, store.writer):
                with self.assertRaises(OwnershipInvalid):
                    call()
            raw.execute("DROP TABLE completion").close()
            with self.assertRaises(SchemaVerificationError):
                store.pending_count()
            self.assertFalse(raw.in_transaction)
