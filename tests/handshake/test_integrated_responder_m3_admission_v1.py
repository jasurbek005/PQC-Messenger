"""Durable responder M3/M4 admission regression.

SQLite DELETE and WAL modes.
Diagnostic admission is not authentication authority.
Synthetic cryptographic adapter only.
"""

import tempfile
import unittest

from pathlib import Path
from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import ContextIdentity, Role
from integrated_m1_v1 import build_m1
from integrated_m2_v1 import build_m2
from integrated_m3_v1 import build_m3
from integrated_m4_v1 import build_m4

from integrated_responder_m3_admission_v1 import (
    ResponderM3AdmissionStore,
)

from integrated_activation_v1 import InstallationBinding

from test_integrated_responder_v1 import SyntheticAdapter


def mutate(data, offset):
    return (
        data[:offset]
        + bytes([data[offset] ^ 1])
        + data[offset + 1:]
    )


class ResponderM3AdmissionRegression:

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.path = Path(self.tmp.name) / "admission.db"

        self.store = ResponderM3AdmissionStore(
            self.path,
            self.mode,
        )

        self.adapter = SyntheticAdapter()
        self.initiator = b"I" * 1984
        self.responder = b"R" * 1984
        self.hid = b"H" * 32
        self.secret = bytes(range(32))

        self.now = 1000
        self.deadline = 61000

        self.ic = ContextIdentity(
            Role.INITIATOR,
            self.initiator,
            self.responder,
            self.hid,
        )

        self.rc = ContextIdentity(
            Role.RESPONDER,
            self.responder,
            self.initiator,
            self.hid,
        )

        self.store.enroll(self.initiator)

        self.revision = self.store.trust_snapshot(
            self.initiator
        )[0]

        first = build_m1(
            self.adapter,
            self.ic,
            self.initiator,
        )

        try:
            self.m1 = first.frame

            self.second = build_m2(
                self.adapter,
                self.rc,
                self.responder,
                self.m1,
                b"C" * 1120,
                self.secret,
            )

            self.m2 = self.second.frame

            status, third = build_m3(
                self.adapter,
                self.ic,
                self.m1,
                self.m2,
                self.secret,
            )

            self.assertEqual(status, "M3_BUILT")

            self.m3 = third.frame

            status, fourth = build_m4(
                self.rc,
                self.second,
                self.m3,
            )

            self.assertEqual(status, "M4_BUILT")

            self.m4 = fourth.frame
            self.keys = fourth.keys

        finally:
            self.adapter.destroy_ephemeral(
                first.ephemeral_handle
            )

    def reserve(self):
        self.assertEqual(
            self.store.reserve(
                self.rc,
                self.revision,
            ),
            "RESERVED",
        )

    def arguments(self, **changes):
        args = {
            "context": self.rc,
            "revision": self.revision,
            "m1": self.m1,
            "m2": self.m2,
            "m3": self.m3,
            "deadline_ms": self.deadline,
            "clock": lambda: self.now,
        }

        args.update(changes)

        return args

    def inspect(self, **changes):
        return self.store.inspect_m3_admission(
            **self.arguments(**changes)
        )

    def inspect_m4(self, **changes):
        args = self.arguments()
        args["m4"] = self.m4
        args.update(changes)

        return self.store.inspect_m4_staging(
            **args
        )

    def assert_denied(self, result):
        self.assertNotEqual(
            result,
            "PREREQUISITES_MET",
        )

    def assert_reserved(self):
        self.assertEqual(
            self.store.replay_state(self.rc),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(),
            1,
        )

        self.assertTrue(self.store.integrity())

    def test_01_valid_m3_admission(self):
        self.reserve()

        self.assertEqual(
            self.inspect(),
            "PREREQUISITES_MET",
        )

        self.assert_reserved()

    def test_02_valid_m4_staging(self):
        self.reserve()

        self.assertEqual(
            self.inspect_m4(),
            "PREREQUISITES_MET",
        )

        self.assert_reserved()

    def test_03_missing_reservation(self):
        self.assert_denied(self.inspect())
        self.assert_denied(self.inspect_m4())

        self.assertEqual(
            self.store.pending_count(),
            0,
        )

    def test_04_malformed_m3(self):
        self.reserve()

        for frame in (
            b"",
            self.m3[:-1],
            self.m3 + b"\x00",
            bytearray(self.m3),
            None,
        ):
            with self.subTest(frame_type=type(frame)):
                self.assertEqual(
                    self.inspect(m3=frame),
                    "INVALID_FRAME",
                )

        self.assert_reserved()

    def test_05_malformed_m4(self):
        self.reserve()

        for frame in (
            b"",
            self.m4[:-1],
            self.m4 + b"\x00",
            bytearray(self.m4),
            None,
        ):
            with self.subTest(frame_type=type(frame)):
                self.assertEqual(
                    self.inspect_m4(m4=frame),
                    "INVALID_FRAME",
                )

        self.assert_reserved()

    def test_06_wrong_m3_handshake_id(self):
        self.reserve()

        self.assertEqual(
            self.inspect(
                m3=mutate(self.m3, 12),
            ),
            "INVALID_FRAME",
        )

        self.assert_reserved()

    def test_07_wrong_m4_handshake_id(self):
        self.reserve()

        self.assertEqual(
            self.inspect_m4(
                m4=mutate(self.m4, 12),
            ),
            "INVALID_FRAME",
        )

        self.assert_reserved()

    def test_08_wrong_m1_identity(self):
        self.reserve()

        for offset in (44, 2028):
            with self.subTest(offset=offset):
                self.assertEqual(
                    self.inspect(
                        m1=mutate(self.m1, offset),
                    ),
                    "INVALID_FRAME",
                )

        self.assert_reserved()

    def test_09_wrong_m2_handshake_id(self):
        self.reserve()

        self.assertEqual(
            self.inspect(
                m2=mutate(self.m2, 12),
            ),
            "INVALID_FRAME",
        )

        self.assert_reserved()

    def test_10_revoked_peer(self):
        self.reserve()

        self.store.revoke(self.initiator)

        self.assertEqual(
            self.inspect(),
            "UNTRUSTED",
        )

        self.assertEqual(
            self.inspect_m4(),
            "UNTRUSTED",
        )

    def test_11_retrusted_peer_stale_revision(self):
        self.reserve()

        self.store.revoke(self.initiator)
        self.store.retrust(self.initiator)

        self.assertEqual(
            self.inspect(),
            "UNTRUSTED",
        )

        self.assert_denied(
            self.inspect_m4()
        )

    def test_12_deadline_boundary(self):
        self.reserve()

        self.now = self.deadline - 1

        self.assertEqual(
            self.inspect(),
            "PREREQUISITES_MET",
        )

        self.now = self.deadline

        self.assertEqual(
            self.inspect(),
            "EXPIRED",
        )

        self.assertEqual(
            self.inspect_m4(),
            "EXPIRED",
        )

        self.now += 1

        self.assertEqual(
            self.inspect(),
            "EXPIRED",
        )

    def test_13_aborted_reservation(self):
        self.reserve()

        self.assertEqual(
            self.store.abort_reservation(
                self.rc,
                self.revision,
            ),
            "ABORTED",
        )

        self.assert_denied(self.inspect())
        self.assert_denied(self.inspect_m4())

        self.assertEqual(
            self.store.replay_state(self.rc),
            "ABORTED",
        )

        self.assertEqual(
            self.store.pending_count(),
            0,
        )

    def test_14_existing_installation_intent(self):
        self.reserve()

        binding = InstallationBinding(
            context=self.rc,
            installation_id=b"J" * 32,
            th5=self.keys.th5,
            generation=1,
            revision=self.revision,
        )

        self.assertEqual(
            self.store.prepare_intent(binding),
            "PREPARED",
        )

        self.assert_denied(self.inspect())
        self.assert_denied(self.inspect_m4())

        self.assertIsNotNone(
            self.store.read_intent(binding)
        )

    def test_15_invalid_arguments(self):
        self.reserve()

        for changes in (
            {"context": self.ic},
            {"context": None},
            {"revision": 0},
            {"revision": True},
            {"deadline_ms": 0},
            {"deadline_ms": True},
            {"clock": None},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.inspect(**changes)

                with self.assertRaises(ValueError):
                    self.inspect_m4(**changes)

        self.assert_reserved()

    def test_16_diagnostic_not_authentication(self):
        self.reserve()

        invalid_m3 = mutate(self.m3, 44)
        invalid_m4 = mutate(self.m4, 44)

        # Structurally valid but cryptographically
        # invalid frames may pass diagnostic admission.
        self.assertEqual(
            self.inspect(m3=invalid_m3),
            "PREREQUISITES_MET",
        )

        self.assertEqual(
            self.inspect_m4(m4=invalid_m4),
            "PREREQUISITES_MET",
        )

        self.assertEqual(
            build_m4(
                self.rc,
                self.second,
                invalid_m3,
            ),
            ("INVALID_MACI", None),
        )

        self.assert_reserved()

    def test_17_repeated_inspection_no_mutation(self):
        self.reserve()

        for _ in range(10):
            self.assertEqual(
                self.inspect(),
                "PREREQUISITES_MET",
            )

            self.assertEqual(
                self.inspect_m4(),
                "PREREQUISITES_MET",
            )

        self.assert_reserved()

        db = self.store.connect()

        try:
            for table in (
                "intent",
                "session",
                "wrapped_keys",
                "outgoing",
                "incoming",
                "completion",
            ):
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM " + table
                    ).fetchone()[0],
                    0,
                )
        finally:
            db.close()

    def test_18_reopen_database(self):
        self.reserve()

        self.store = ResponderM3AdmissionStore(
            self.path,
            self.mode,
        )

        self.assertEqual(
            self.inspect(),
            "PREREQUISITES_MET",
        )

        self.assertEqual(
            self.inspect_m4(),
            "PREREQUISITES_MET",
        )

        self.assert_reserved()

    def test_19_storage_failure_propagates(self):
        self.reserve()

        with patch.object(
            self.store,
            "writer",
            side_effect=RuntimeError(
                "Injected storage failure"
            ),
        ):
            with self.assertRaises(RuntimeError):
                self.inspect()

            with self.assertRaises(RuntimeError):
                self.inspect_m4()

        self.assert_reserved()

    def test_20_recovery_reservation_denied(self):
        self.reserve()

        with self.store.writer() as db:
            db.execute(
                """UPDATE replay
                   SET state='RECOVERY'
                   WHERE replay_key=?""",
                (self.rc.replay_key,),
            )

        self.assert_denied(self.inspect())
        self.assert_denied(self.inspect_m4())

        self.assertEqual(
            self.store.replay_state(self.rc),
            "RECOVERY",
        )


class TestResponderM3AdmissionDelete(
    ResponderM3AdmissionRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestResponderM3AdmissionWal(
    ResponderM3AdmissionRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main(verbosity=2)
