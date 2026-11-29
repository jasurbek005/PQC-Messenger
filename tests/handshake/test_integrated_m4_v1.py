"""Canonical M4 security regression.

Synthetic KEM and signatures.
Real reference HMAC, HKDF and transcript operations.
No production security certification.
"""

import unittest

from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import ContextIdentity, Role

from integrated_crypto_v1 import (
    verify_m4,
    application_keys,
)

from integrated_m1_v1 import build_m1
from integrated_m2_v1 import build_m2
from integrated_m3_v1 import build_m3
from integrated_m4_v1 import M4Candidate, build_m4

from test_integrated_responder_v1 import SyntheticAdapter


def mutate(data, offset):
    return (
        data[:offset]
        + bytes([data[offset] ^ 1])
        + data[offset + 1:]
    )


class TestIntegratedM4(unittest.TestCase):

    def setUp(self):
        self.adapter = SyntheticAdapter()

        self.initiator = b"I" * 1984
        self.responder = b"R" * 1984
        self.hid = b"H" * 32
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

        self.m1, self.original, self.third = (
            self.make_chain(self.ic, self.rc)
        )

        self.m2 = self.original.frame
        self.m3 = self.third.frame

    def make_chain(self, ic, rc):
        first = build_m1(
            self.adapter,
            ic,
            ic.local_identity,
        )

        try:
            second = build_m2(
                self.adapter,
                rc,
                rc.local_identity,
                first.frame,
                b"C" * 1120,
                self.secret,
            )

            status, third = build_m3(
                self.adapter,
                ic,
                first.frame,
                second.frame,
                self.secret,
            )

            self.assertEqual(status, "M3_BUILT")

            return first.frame, second, third

        finally:
            self.adapter.destroy_ephemeral(
                first.ephemeral_handle
            )

    def valid(self):
        status, candidate = build_m4(
            self.rc,
            self.original,
            self.m3,
        )

        self.assertEqual(status, "M4_BUILT")
        self.assertIs(type(candidate), M4Candidate)

        return candidate

    def assert_rejected(self, frame, expected):
        with patch(
            "integrated_m4_v1.make_m4",
            side_effect=AssertionError(
                "Unexpected M4 construction"
            ),
        ), patch(
            "integrated_m4_v1.application_keys",
            side_effect=AssertionError(
                "Unexpected application key derivation"
            ),
        ):
            self.assertEqual(
                build_m4(
                    self.rc,
                    self.original,
                    frame,
                ),
                (expected, None),
            )

    def test_01_valid_m4(self):
        candidate = self.valid()

        self.assertEqual(candidate.context, self.rc)
        self.assertEqual(candidate.m1, self.m1)
        self.assertEqual(candidate.m2, self.m2)
        self.assertEqual(candidate.m3, self.m3)

        self.assertTrue(
            verify_m4(
                self.m1,
                self.m2,
                self.m3,
                candidate.frame,
                self.original.keys,
            )
        )

    def test_02_canonical_frame(self):
        candidate = self.valid()

        self.assertEqual(len(candidate.frame), 76)
        self.assertEqual(candidate.frame[:4], b"PQCH")
        self.assertEqual(candidate.frame[4], 1)
        self.assertEqual(candidate.frame[5], 4)
        self.assertEqual(candidate.frame[12:44], self.hid)

    def test_03_directional_key_agreement(self):
        candidate = self.valid()

        initiator_keys = application_keys(
            self.m1,
            self.m2,
            self.m3,
            candidate.frame,
            self.third.keys,
        )

        self.assertEqual(
            candidate.keys,
            initiator_keys,
        )

        self.assertEqual(len(candidate.keys.i2r), 32)
        self.assertEqual(len(candidate.keys.r2i), 32)

        self.assertNotEqual(
            candidate.keys.i2r,
            candidate.keys.r2i,
        )

    def test_04_deterministic_m4(self):
        first = self.valid()
        second = self.valid()

        self.assertEqual(first.frame, second.frame)
        self.assertEqual(first.keys, second.keys)

    def test_05_all_maci_bytes_tampered(self):
        for offset in range(44, 76):
            with self.subTest(offset=offset):
                self.assert_rejected(
                    mutate(self.m3, offset),
                    "INVALID_MACI",
                )

    def test_06_wrong_handshake_id(self):
        self.assert_rejected(
            mutate(self.m3, 12),
            "INVALID_FRAME",
        )

    def test_07_invalid_headers(self):
        for offset in range(12):
            with self.subTest(offset=offset):
                self.assert_rejected(
                    mutate(self.m3, offset),
                    "INVALID_FRAME",
                )

    def test_08_invalid_frame_types_and_sizes(self):
        for frame in (
            b"",
            self.m3[:-1],
            self.m3 + b"\x00",
            bytearray(self.m3),
            memoryview(self.m3),
            None,
            "invalid",
        ):
            with self.subTest(kind=type(frame)):
                self.assert_rejected(
                    frame,
                    "INVALID_FRAME",
                )

    def test_09_wrong_role(self):
        with self.assertRaises(ValueError):
            build_m4(
                self.ic,
                self.original,
                self.m3,
            )

    def test_10_wrong_context(self):
        other = replace(
            self.rc,
            handshake_id=b"X" * 32,
        )

        with self.assertRaises(ValueError):
            build_m4(
                other,
                self.original,
                self.m3,
            )

    def test_11_invalid_candidate_type(self):
        with self.assertRaises(ValueError):
            build_m4(
                self.rc,
                object(),
                self.m3,
            )

    def test_12_corrupted_stored_macr(self):
        corrupted = replace(
            self.original,
            frame=mutate(self.m2, 4600),
        )

        with patch(
            "integrated_m4_v1.make_m4",
            side_effect=AssertionError(
                "Unexpected M4 construction"
            ),
        ):
            with self.assertRaises(ValueError):
                build_m4(
                    self.rc,
                    corrupted,
                    self.m3,
                )

    def test_13_corrupted_m1_transcript(self):
        corrupted = replace(
            self.original,
            m1=mutate(self.m1, 8600),
        )

        with self.assertRaises(ValueError):
            build_m4(
                self.rc,
                corrupted,
                self.m3,
            )

    def test_14_same_hid_different_transcript(self):
        _, second, third = self.make_chain(
            self.ic,
            self.rc,
        )

        self.assertNotEqual(
            self.m2,
            second.frame,
        )

        self.assert_rejected(
            third.frame,
            "INVALID_MACI",
        )

    def test_15_local_maca_failure(self):
        valid = self.valid()

        with patch(
            "integrated_m4_v1.make_m4",
            return_value=mutate(valid.frame, 75),
        ), patch(
            "integrated_m4_v1.application_keys",
            side_effect=AssertionError(
                "Unexpected key derivation"
            ),
        ):
            with self.assertRaises(ValueError):
                build_m4(
                    self.rc,
                    self.original,
                    self.m3,
                )

    def test_16_invalid_maci_then_valid(self):
        for _ in range(10):
            self.assert_rejected(
                mutate(self.m3, 44),
                "INVALID_MACI",
            )

        self.valid()

    def test_17_no_kem_or_signature_operations(self):
        with patch.object(
            self.adapter,
            "encapsulate",
            side_effect=AssertionError(
                "Unexpected encapsulation"
            ),
        ), patch.object(
            self.adapter,
            "decapsulate",
            side_effect=AssertionError(
                "Unexpected decapsulation"
            ),
        ), patch.object(
            self.adapter,
            "sign",
            side_effect=AssertionError(
                "Unexpected signing"
            ),
        ), patch.object(
            self.adapter,
            "verify",
            side_effect=AssertionError(
                "Unexpected signature verification"
            ),
        ):
            self.valid()

    def test_18_tampered_m4_rejected(self):
        candidate = self.valid()

        for offset in range(44, 76):
            with self.subTest(offset=offset):
                self.assertFalse(
                    verify_m4(
                        self.m1,
                        self.m2,
                        self.m3,
                        mutate(candidate.frame, offset),
                        self.original.keys,
                    )
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
