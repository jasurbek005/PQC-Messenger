"""Persistent initiator admission security regression.

SQLite DELETE and WAL modes.
Synthetic signature and KEM adapter.
No network publication or installation authority.
"""

import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from integrated_v1 import ContextIdentity, Role

from integrated_m1_v1 import build_m1
from integrated_m2_v1 import build_m2
from integrated_m3_v1 import build_m3

from integrated_initiator_admission_v1 import (
    AuthenticatedM2,
    InitiatorAdmissionStore,
    authenticate_m2,
)

from test_integrated_responder_v1 import SyntheticAdapter
from test_integrated_m3_v1 import mutate


class InitiatorAdmissionRegression:

    def setUp(self):

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.store = InitiatorAdmissionStore(
            Path(self.tmp.name) / "initiator.db",
            self.mode,
        )

        self.adapter = SyntheticAdapter()

        self.initiator = b"I" * 1984
        self.responder = b"R" * 1984
        self.hid = b"H" * 32

        self.now = 1000
        self.deadline = 61000
        self.revision = 1
        self.secret = bytes(range(32))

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

        self.assertTrue(
            self.store.enroll(self.responder)
        )

        first = build_m1(
            self.adapter,
            self.ic,
            self.initiator,
        )

        self.addCleanup(
            self.adapter.destroy_ephemeral,
            first.ephemeral_handle,
        )

        self.m1 = first.frame

        second = build_m2(
            self.adapter,
            self.rc,
            self.responder,
            self.m1,
            b"C" * 1120,
            self.secret,
        )

        self.m2 = second.frame

        status, third = build_m3(
            self.adapter,
            self.ic,
            self.m1,
            self.m2,
            self.secret,
        )

        self.assertEqual(status, "M3_BUILT")
        self.m3 = third.frame

    def reserve(self):

        self.assertEqual(
            self.store.reserve(
                self.ic,
                self.revision,
            ),
            "RESERVED",
        )

    def authenticate(self, m1=None, m2=None):

        return authenticate_m2(
            self.store,
            self.adapter,
            self.ic,
            self.revision,
            self.m1 if m1 is None else m1,
            self.m2 if m2 is None else m2,
            self.deadline,
            lambda: self.now,
        )

    def staging(self, m3=None):

        return self.store.inspect_m3_staging(
            self.ic,
            self.revision,
            self.m1,
            self.m2,
            self.m3 if m3 is None else m3,
            self.deadline,
            lambda: self.now,
        )

    def assert_reserved(self):

        self.assertEqual(
            self.store.replay_state(self.ic),
            "RESERVED",
        )

        self.assertEqual(
            self.store.pending_count(), 1
        )

        self.assertTrue(self.store.integrity())

    def test_01_valid_authentication(self):

        self.reserve()

        status, result = self.authenticate()

        self.assertEqual(status, "AUTHENTICATED")
        self.assertIsInstance(result, AuthenticatedM2)

        self.assertEqual(result.context, self.ic)
        self.assertEqual(result.revision, 1)
        self.assertEqual(result.m1, self.m1)
        self.assertEqual(result.frame, self.m2)
        self.assertEqual(
            result.deadline_ms, self.deadline
        )

        self.assert_reserved()

    def test_02_missing_reservation(self):

        with patch.object(
            self.adapter,
            "verify",
            side_effect=AssertionError(
                "Verification before durable admission"
            ),
        ):
            self.assertEqual(
                self.authenticate(),
                ("INVALID_RESERVATION", None),
            )

        self.assertEqual(
            self.store.pending_count(), 0
        )

    def test_03_malformed_m2(self):

        self.reserve()

        for invalid in (
            b"",
            self.m2[:-1],
            self.m2 + b"\x00",
            bytearray(self.m2),
            mutate(self.m2, 0),
            mutate(self.m2, 5),
            mutate(self.m2, 12),
        ):
            with self.subTest(kind=type(invalid)):

                with patch.object(
                    self.adapter,
                    "verify",
                    side_effect=AssertionError(
                        "Malformed frame reached verification"
                    ),
                ):
                    self.assertEqual(
                        self.authenticate(m2=invalid),
                        ("INVALID_FRAME", None),
                    )

        self.assert_reserved()

    def test_04_invalid_signature(self):

        self.reserve()

        self.assertEqual(
            self.authenticate(
                m2=mutate(self.m2, 1196)
            ),
            ("AUTHENTICATION_FAILED", None),
        )

        self.assert_reserved()

    def test_05_wrong_m1_binding(self):

        self.reserve()

        for offset in (44, 2028, 12):

            with self.subTest(offset=offset):

                self.assertEqual(
                    self.authenticate(
                        m1=mutate(self.m1, offset)
                    ),
                    ("INVALID_FRAME", None),
                )

        self.assert_reserved()

    def test_06_revoked_peer(self):

        self.reserve()

        self.store.revoke(self.responder)

        with patch.object(
            self.adapter,
            "verify",
            side_effect=AssertionError(
                "Revoked peer reached verification"
            ),
        ):
            self.assertEqual(
                self.authenticate(),
                ("UNTRUSTED", None),
            )

    def test_07_revoke_during_verification(self):

        self.reserve()

        original = self.adapter.verify

        def verify(*args):

            result = original(*args)

            self.store.revoke(self.responder)

            return result

        with patch.object(
            self.adapter, "verify",
            side_effect=verify,
        ):
            self.assertEqual(
                self.authenticate(),
                ("UNTRUSTED", None),
            )

        self.assertTrue(self.store.integrity())

    def test_08_revision_mismatch(self):

        self.reserve()

        original = self.adapter.verify

        def verify(*args):

            result = original(*args)

            self.store.revoke(self.responder)
            self.store.retrust(self.responder)

            return result

        with patch.object(
            self.adapter, "verify",
            side_effect=verify,
        ):
            self.assertEqual(
                self.authenticate(),
                ("UNTRUSTED", None),
            )

        self.assertEqual(
            self.store.trust_snapshot(self.responder),
            (3, 1, 0),
        )

    def test_09_deadline_boundary(self):

        self.reserve()

        self.now = self.deadline - 1

        self.assertEqual(
            self.authenticate()[0],
            "AUTHENTICATED",
        )

        self.now = self.deadline

        self.assertEqual(
            self.authenticate(),
            ("EXPIRED", None),
        )

        self.assert_reserved()

    def test_10_expiration_during_verification(self):

        self.reserve()

        original = self.adapter.verify

        def verify(*args):

            result = original(*args)
            self.now = self.deadline

            return result

        with patch.object(
            self.adapter, "verify",
            side_effect=verify,
        ):
            self.assertEqual(
                self.authenticate(),
                ("EXPIRED", None),
            )

        self.assert_reserved()

    def test_11_backward_clock(self):

        self.reserve()

        original = self.adapter.verify

        def verify(*args):

            result = original(*args)
            self.now -= 1

            return result

        with patch.object(
            self.adapter, "verify",
            side_effect=verify,
        ):
            with self.assertRaises(ValueError):
                self.authenticate()

        self.assert_reserved()

    def test_12_valid_staging(self):

        self.reserve()

        self.assertEqual(
            self.staging(),
            "PREREQUISITES_MET",
        )

        self.now = self.deadline

        self.assertEqual(
            self.staging(),
            "EXPIRED",
        )

        self.assert_reserved()

    def test_13_malformed_m3(self):

        self.reserve()

        for invalid in (
            b"",
            self.m3[:-1],
            self.m3 + b"\x00",
            bytearray(self.m3),
            mutate(self.m3, 0),
            mutate(self.m3, 5),
            mutate(self.m3, 12),
        ):
            with self.subTest(kind=type(invalid)):

                self.assertEqual(
                    self.staging(invalid),
                    "INVALID_FRAME",
                )

        self.assert_reserved()

    def test_14_aborted_reservation(self):

        self.reserve()

        self.assertEqual(
            self.store.abort_reservation(
                self.ic,
                self.revision,
            ),
            "ABORTED",
        )

        self.assertEqual(
            self.authenticate(),
            ("INVALID_RESERVATION", None),
        )

        self.assertEqual(
            self.staging(),
            "INVALID_RESERVATION",
        )

        self.assertEqual(
            self.store.replay_state(self.ic),
            "ABORTED",
        )

        self.assertEqual(
            self.store.pending_count(), 0
        )

    def test_15_no_kem_operations(self):

        self.reserve()

        with (
            patch.object(
                self.adapter,
                "generate_ephemeral",
                side_effect=AssertionError("Unexpected keygen"),
            ),
            patch.object(
                self.adapter,
                "encapsulate",
                side_effect=AssertionError("Unexpected encap"),
            ),
            patch.object(
                self.adapter,
                "decapsulate",
                side_effect=AssertionError("Unexpected decap"),
            ),
            patch.object(
                self.adapter,
                "destroy_ephemeral",
                side_effect=AssertionError("Unexpected destroy"),
            ),
        ):
            self.assertEqual(
                self.authenticate()[0],
                "AUTHENTICATED",
            )

            self.assertEqual(
                self.staging(),
                "PREREQUISITES_MET",
            )

    def test_16_reservation_preservation(self):

        self.reserve()

        for _ in range(10):

            self.assertEqual(
                self.authenticate(
                    m2=mutate(self.m2, 1196)
                ),
                ("AUTHENTICATION_FAILED", None),
            )

            self.assert_reserved()

        self.assertEqual(
            self.authenticate()[0],
            "AUTHENTICATED",
        )

        self.assert_reserved()

        with self.store.writer() as db:

            for table in ("intent", "session"):

                count = db.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]

                self.assertEqual(count, 0)


class TestInitiatorAdmissionDelete(
    InitiatorAdmissionRegression,
    unittest.TestCase,
):
    mode = "DELETE"


class TestInitiatorAdmissionWal(
    InitiatorAdmissionRegression,
    unittest.TestCase,
):
    mode = "WAL"


if __name__ == "__main__":
    unittest.main()
