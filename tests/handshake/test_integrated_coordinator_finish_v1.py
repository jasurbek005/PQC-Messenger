"""Synthetic staging through verified local persistence. No network or real wrapping."""
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch
import unittest

from integrated_initiator_v1 import InitiatorCoordinator
from integrated_responder_v1 import ResponderCoordinator
from integrated_managed_coordinator_v1 import ManagedCoordinatorStore
from integrated_v1 import ProtocolState
from test_integrated_managed_coordinator_v1 import I, R, LoopbackAdapter
from test_integrated_managed_schema_init_v1 import setup_pair


@contextmanager
def staged(mode):
    calls = []
    now = [1000]

    def wrap(item, send, receive):
        calls.append((item, send, receive))
        return b"S" * 94

    def store(writer, auth, peer):
        writer.initialize_schema(authority=auth, journal_mode=mode, with_sessions=True)
        txn = writer.begin_write()
        txn.enroll_peer(peer)
        txn.commit()
        return ManagedCoordinatorStore(writer, authority=auth, wrap_keys=wrap)

    with setup_pair(mode) as (a, da, aa), setup_pair(mode) as (b, db, ab):
        left = InitiatorCoordinator(store(a, aa, R), LoopbackAdapter(), I, I, lambda: now[0])
        right = ResponderCoordinator(store(b, ab, I), LoopbackAdapter(), R, R, lambda: now[0])
        s1, ih = left.start(R)
        first = next(iter(left._candidates.values()))
        s2, rh = right.receive_m1(first.frame)
        second = next(iter(right._candidates.values()))
        s3 = left.receive_m2(ih, second.frame)
        third = next(iter(left._m3_candidates.values()))
        s4 = right.receive_m3(rh, third.frame)
        assert (s1, s2, s3, s4) == ("M1_STAGED", "M2_STAGED", "M3_STAGED", "M4_STAGED")
        frame = next(iter(right._m4_candidates.values()))[1].frame
        yield left, right, ih, rh, frame, da, db, calls, now, a


class CoordinatorFinishTests(unittest.TestCase):
    def test_two_sided_install_directionality_and_replay(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), staged(mode) as data:
                left, right, ih, rh, frame, da, db, calls, _, _ = data
                self.assertEqual(right.install_staged(rh), "ESTABLISHED")
                self.assertEqual(left.receive_m4(ih, frame), "ESTABLISHED")
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0][0].sid, calls[1][0].sid)
                self.assertEqual(calls[0][1:], calls[1][:0:-1])
                for coord, raw in ((left, da), (right, db)):
                    self.assertEqual(coord.registry_count(), 0)
                    self.assertEqual(coord.pending_count(), 0)
                    self.assertEqual(raw.execute("SELECT state FROM replay").fetchone(), ("CONSUMED",))
                    self.assertEqual(raw.execute("SELECT state,fence FROM intent").fetchone(),
                                     ("COMMITTED", 1))
                    self.assertEqual(raw.execute("SELECT sid FROM session").fetchall(),
                                     [(calls[0][0].sid,)])
                self.assertEqual(db.execute("SELECT m4 FROM completion").fetchone(), (frame,))
                self.assertEqual(da.execute("SELECT * FROM completion").fetchall(), [])
                self.assertEqual(left.receive_m4(ih, frame), "NOT_FOUND")
                self.assertEqual(right.install_staged(rh), "NOT_FOUND")
                self.assertEqual(len(calls), 2)

    def test_bad_m4_and_foreign_handle_do_not_consume_candidate(self):
        with staged("WAL") as data:
            left, _, ih, _, frame, db, _, calls, _, _ = data
            self.assertEqual(left.receive_m4(replace(ih), frame), "NOT_FOUND")
            self.assertEqual(left.receive_m4(ih, frame[:-1]), "INVALID_FRAME")
            self.assertEqual(left.receive_m4(ih, frame[:-1]+bytes([frame[-1]^1])), "INVALID_MACA")
            self.assertEqual(calls, [])
            self.assertEqual(db.execute("SELECT * FROM intent").fetchall(), [])
            self.assertEqual(left.receive_m4(ih, frame), "ESTABLISHED")

    def test_revocation_and_deadline(self):
        with staged("DELETE") as data:
            left, right, ih, rh, frame, da, db, calls, now, a = data
            txn = a.begin_write()
            txn.revoke_peer(R)
            txn.commit()
            self.assertEqual(left.receive_m4(ih, frame), "UNTRUSTED")
            now[0] = right.snapshot(rh)[4]
            self.assertEqual(right.install_staged(rh), "EXPIRED")
            self.assertEqual(calls, [])
            for raw in (da, db):
                self.assertEqual(raw.execute("SELECT * FROM intent").fetchall(), [])

    def test_uncertain_after_commit_never_reinstalls(self):
        with staged("WAL") as data:
            left, _, ih, _, frame, db, _, calls, _, a = data
            with patch.object(a, "reconcile", side_effect=RuntimeError("lost result")):
                with self.assertRaisesRegex(RuntimeError, "lost result"):
                    left.receive_m4(ih, frame)
            self.assertEqual(left.snapshot(ih)[0], ProtocolState.RECOVERY_REQUIRED)
            self.assertEqual(left.recovery_binding(ih), calls[0][0])
            self.assertEqual(left.receive_m4(ih, frame), "RECOVERY_REQUIRED")
            self.assertEqual(left.cancel_staged(ih), "INVALID_STATE")
            self.assertEqual(len(calls), 1)
            self.assertEqual(db.execute("SELECT state FROM intent").fetchall(), [("COMMITTED",)])

    def test_candidate_substitution_fails_closed(self):
        with staged("DELETE") as data:
            left, right, ih, rh, frame, _, _, calls, _, _ = data
            key = ih.context.replay_key
            left._m3_candidates[key] = replace(left._m3_candidates[key])
            with self.assertRaises(RuntimeError):
                left.receive_m4(ih, frame)
            key = rh.context.replay_key
            ticket, candidate = right._m4_candidates[key]
            right._m4_candidates[key] = (replace(ticket), candidate)
            with self.assertRaises(RuntimeError):
                right.install_staged(rh)
            self.assertEqual(calls, [])

    def test_no_wrapper_and_expiry_after_prepare(self):
        with staged("WAL") as data:
            left, right, ih, rh, frame, da, db, calls, now, _ = data
            right._store._wrap_keys = None
            self.assertEqual(right.install_staged(rh), "INSTALLATION_UNAVAILABLE")
            self.assertEqual(db.execute("SELECT * FROM intent").fetchall(), [])
            deadline = left.snapshot(ih)[4]
            prepare = left._store._prepare_writer

            def delay(item):
                result = prepare(item)
                now[0] = deadline
                return result

            with patch.object(left._store, "_prepare_writer", side_effect=delay):
                self.assertEqual(left.receive_m4(ih, frame), "RECOVERY_REQUIRED")
            self.assertEqual(da.execute("SELECT * FROM session").fetchall(), [])
            self.assertEqual(da.execute("SELECT state,fence FROM intent").fetchall(), [("PENDING", 1)])
            self.assertEqual(left.recovery_binding(ih), calls[0][0])
