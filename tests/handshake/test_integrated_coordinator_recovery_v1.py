"""Recovery through the public synchronous coordinators with synthetic keys."""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import ProtocolState
from test_integrated_coordinator_finish_v1 import staged
from test_integrated_managed_coordinator_v1 import R


class CoordinatorRecoveryTests(unittest.TestCase):
    def test_report_lost_after_commit_preserves_counters(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), staged(mode) as data:
                left, right, ih, rh, frame, da, db, calls, _, _ = data
                for coord, handle, raw, finish in (
                    (right, rh, db, lambda: right.install_staged(rh)),
                    (left, ih, da, lambda: left.receive_m4(ih, frame)),
                ):
                    self.assertEqual(coord.recover(handle), "INVALID_STATE")
                    with patch.object(coord._store, "_inspect_installation",
                                      side_effect=RuntimeError("lost result")):
                        with self.assertRaisesRegex(RuntimeError, "lost result"):
                            finish()
                    self.assertEqual(coord.snapshot(handle)[0], ProtocolState.RECOVERY_REQUIRED)
                    raw.execute("UPDATE outgoing SET next_counter=17").close()
                    raw.execute("UPDATE incoming SET last_counter=8").close()
                    self.assertEqual(coord.recover(replace(handle)), "NOT_FOUND")
                    with patch.object(coord._store, "_install_once",
                                      side_effect=AssertionError("unexpected reinstall")):
                        self.assertEqual(coord.recover(handle), "ESTABLISHED")
                    self.assertIsNone(coord.recovery_binding(handle))
                    self.assertEqual(coord.registry_count(), 0)
                    self.assertEqual(coord.recover(handle), "NOT_FOUND")
                    self.assertEqual(raw.execute("SELECT next_counter FROM outgoing").fetchone(), (17,))
                    self.assertEqual(raw.execute("SELECT last_counter FROM incoming").fetchone(), (8,))
                    self.assertEqual(raw.execute("SELECT fence FROM intent").fetchone(), (1,))
                self.assertEqual(len(calls), 2)

    def test_no_install_fenced_and_aborted_once(self):
        for mode in ("DELETE", "WAL"):
            with self.subTest(mode=mode), staged(mode) as data:
                left, right, ih, rh, frame, da, db, calls, _, _ = data
                for coord, handle, raw, finish in (
                    (left, ih, da, lambda: left.receive_m4(ih, frame)),
                    (right, rh, db, lambda: right.install_staged(rh)),
                ):
                    with patch.object(coord._store, "_install_once", return_value="EXPIRED"):
                        self.assertEqual(finish(), "RECOVERY_REQUIRED")
                    self.assertEqual(coord.recover(handle), "ABORTED")
                    self.assertEqual(coord.recover(handle), "NOT_FOUND")
                    self.assertEqual(coord.pending_count(), 0)
                    self.assertEqual(raw.execute("SELECT state,fence FROM intent").fetchone(),
                                     ("ABORTED", 2))
                    self.assertEqual(raw.execute("SELECT state FROM replay").fetchone(), ("ABORTED",))
                    self.assertEqual(raw.execute("SELECT * FROM session").fetchall(), [])
                    self.assertEqual(coord._store.reserve(handle.context, 1), "DUPLICATE")
                self.assertEqual(len(calls), 2)

    def test_interruption_after_fence_is_retryable(self):
        with staged("WAL") as data:
            left, _, ih, _, frame, da, _, _, _, writer = data
            with patch.object(writer, "install_session", side_effect=sqlite3.OperationalError):
                with self.assertRaises(sqlite3.OperationalError):
                    left.receive_m4(ih, frame)
            item = left.recovery_binding(ih)
            with patch.object(writer, "finalize_abort", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    left.recover(ih)
            self.assertIs(left.recovery_binding(ih), item)
            self.assertEqual(da.execute("SELECT state FROM replay").fetchone(), ("RECOVERY",))
            self.assertEqual(left.recover(ih), "ABORTED")
            self.assertEqual(da.execute("SELECT fence FROM intent").fetchone(), (2,))

    def test_reported_durable_then_missing_never_aborts(self):
        with staged("DELETE") as data:
            left, _, ih, _, frame, da, _, _, _, writer = data
            with patch.object(writer, "install_session", return_value="DURABLE"):
                self.assertEqual(left.receive_m4(ih, frame), "RECOVERY_REQUIRED")
            self.assertEqual(left.recover(ih), "CONFLICT")
            self.assertEqual(da.execute("SELECT state,fence FROM intent").fetchone(), ("PENDING", 1))
            self.assertEqual(da.execute("SELECT state FROM replay").fetchone(), ("RESERVED",))
            self.assertIsNotNone(left.recovery_binding(ih))

    def test_policy_and_record_failures_keep_evidence(self):
        with staged("WAL") as data:
            left, _, ih, _, frame, da, _, _, now, writer = data
            with patch.object(writer, "reconcile", return_value="PARTIAL"):
                self.assertEqual(left.receive_m4(ih, frame), "RECOVERY_REQUIRED")
            item = left.recovery_binding(ih)
            left._installations[ih.context.replay_key] = replace(item)
            self.assertEqual(left.recover(ih), "CONFLICT")
            left._installations[ih.context.replay_key] = item
            now[0] = left.snapshot(ih)[4]
            self.assertEqual(left.recover(ih), "EXPIRED")
            txn = writer.begin_write()
            txn.revoke_peer(R)
            txn.commit()
            self.assertEqual(left.recover(ih), "POLICY_BLOCKED")
            da.execute("DELETE FROM wrapped_keys").close()
            self.assertEqual(left.recover(ih), "PARTIAL")
            self.assertIs(left.recovery_binding(ih), item)
            self.assertEqual(left.snapshot(ih)[0], ProtocolState.RECOVERY_REQUIRED)
