"""Persistent canonical M3 security regression.

Synthetic signature and KEM adapter.
Real transcript, HKDF and HMAC reference operations.
No production security certification.
"""

import unittest

from dataclasses import replace
from unittest.mock import patch

from integrated_v1 import (
    ContextIdentity,
    Role,
)

from integrated_crypto_v1 import (
    verify_m3,
    make_m4,
    verify_m4,
    application_keys,
)

from integrated_m1_v1 import build_m1

from integrated_m2_v1 import (
    build_m2,
    verify_m2_signature,
)

from integrated_m3_v1 import (
    M3Candidate,
    build_m3,
)

from test_integrated_responder_v1 import (
    SyntheticAdapter,
)


def mutate(data, offset):
    return (
        data[:offset]
        + bytes([data[offset] ^ 1])
        + data[offset + 1:]
    )


class TestIntegratedM3(unittest.TestCase):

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

        self.second = build_m2(
            self.adapter,
            self.rc,
            self.responder,
            self.m1,
            b"C" * 1120,
            self.secret,
        )

        self.m2 = self.second.frame

    def build(self):

        status, candidate = build_m3(
            self.adapter,
            self.ic,
            self.m1,
            self.m2,
            self.secret,
        )

        self.assertEqual(status, "M3_BUILT")
        self.assertIsInstance(candidate, M3Candidate)

        return candidate

    def test_01_valid_m3(self):

        result = self.build()

        self.assertEqual(result.context, self.ic)
        self.assertEqual(result.m1, self.m1)
        self.assertEqual(result.m2, self.m2)

        self.assertTrue(
            verify_m3(
                self.m1,
                self.m2,
                result.frame,
                self.second.keys,
            )
        )

    def test_02_frame_structure(self):

        frame = self.build().frame

        self.assertEqual(len(frame), 76)
        self.assertEqual(frame[:4], b"PQCH")
        self.assertEqual(frame[4], 1)
        self.assertEqual(frame[5], 3)
        self.assertEqual(frame[6:8], b"\x00\x01")
        self.assertEqual(frame[8:12], b"\x00\x00\x00\x40")
        self.assertEqual(frame[12:44], self.hid)
        self.assertEqual(len(frame[44:]), 32)

    def test_03_confirmation_keys(self):

        result = self.build()

        for name in (
            "responder",
            "initiator",
            "acknowledgement",
            "application_root",
        ):
            self.assertEqual(
                getattr(result.keys, name),
                getattr(self.second.keys, name),
            )

    def test_04_deterministic_m3(self):

        first = self.build()
        second = self.build()

        self.assertEqual(first.frame, second.frame)

    def test_05_invalid_signature(self):

        invalid = mutate(self.m2, 1196)

        with patch(
            "integrated_m3_v1.confirmation_keys",
            side_effect=AssertionError(
                "KDF before authentication"
            ),
        ):
            self.assertEqual(
                build_m3(
                    self.adapter,
                    self.ic,
                    self.m1,
                    invalid,
                    self.secret,
                ),
                ("AUTHENTICATION_FAILED", None),
            )

    def test_06_invalid_macr(self):

        for offset in (4569, 4585, 4600):

            with self.subTest(offset=offset):

                invalid = mutate(self.m2, offset)

                self.assertTrue(
                    verify_m2_signature(
                        self.adapter,
                        self.ic,
                        self.m1,
                        invalid,
                    )
                )

                with patch(
                    "integrated_m3_v1.make_m3",
                    side_effect=AssertionError(
                        "M3 before valid MacR"
                    ),
                ):
                    self.assertEqual(
                        build_m3(
                            self.adapter,
                            self.ic,
                            self.m1,
                            invalid,
                            self.secret,
                        ),
                        ("INVALID_MACR", None),
                    )

    def test_07_wrong_secret(self):

        self.assertEqual(
            build_m3(
                self.adapter,
                self.ic,
                self.m1,
                self.m2,
                b"X" * 32,
            ),
            ("INVALID_MACR", None),
        )

    def test_08_signed_region_tampering(self):

        for offset in (
            44, 75, 76, 600,
            1195, 1196, 3000, 4568,
        ):
            with self.subTest(offset=offset):

                self.assertEqual(
                    build_m3(
                        self.adapter,
                        self.ic,
                        self.m1,
                        mutate(self.m2, offset),
                        self.secret,
                    ),
                    ("AUTHENTICATION_FAILED", None),
                )

    def test_09_m1_transcript_tampering(self):

        for offset in (4012, 5227, 5228, 8600):

            with self.subTest(offset=offset):

                self.assertEqual(
                    build_m3(
                        self.adapter,
                        self.ic,
                        mutate(self.m1, offset),
                        self.m2,
                        self.secret,
                    ),
                    ("AUTHENTICATION_FAILED", None),
                )

    def test_10_invalid_frame_lengths(self):

        for invalid in (
            b"",
            self.m2[:-1],
            self.m2 + b"\x00",
            bytearray(self.m2),
        ):
            with self.subTest(kind=type(invalid)):

                with self.assertRaises(ValueError):

                    build_m3(
                        self.adapter,
                        self.ic,
                        self.m1,
                        invalid,
                        self.secret,
                    )

    def test_11_wrong_handshake_id(self):

        with self.assertRaises(ValueError):

            build_m3(
                self.adapter,
                self.ic,
                self.m1,
                mutate(self.m2, 12),
                self.secret,
            )

    def test_12_wrong_role(self):

        with self.assertRaises(ValueError):

            build_m3(
                self.adapter,
                self.rc,
                self.m1,
                self.m2,
                self.secret,
            )

    def test_13_invalid_secret_types(self):

        for invalid in (
            b"",
            b"S" * 31,
            b"S" * 33,
            bytearray(self.secret),
            None,
            "S" * 32,
        ):
            with self.subTest(kind=type(invalid)):

                with self.assertRaises(ValueError):

                    build_m3(
                        self.adapter,
                        self.ic,
                        self.m1,
                        self.m2,
                        invalid,
                    )

    def test_14_m4_continuity(self):

        result = self.build()

        m4 = make_m4(
            self.m1,
            self.m2,
            result.frame,
            self.second.keys,
        )

        self.assertEqual(len(m4), 76)

        self.assertTrue(
            verify_m4(
                self.m1,
                self.m2,
                result.frame,
                m4,
                result.keys,
            )
        )

        self.assertFalse(
            verify_m4(
                self.m1,
                self.m2,
                result.frame,
                mutate(m4, 75),
                result.keys,
            )
        )

    def test_15_directional_keys(self):

        result = self.build()

        m4 = make_m4(
            self.m1,
            self.m2,
            result.frame,
            self.second.keys,
        )

        initiator = application_keys(
            self.m1,
            self.m2,
            result.frame,
            m4,
            result.keys,
        )

        responder = application_keys(
            self.m1,
            self.m2,
            result.frame,
            m4,
            self.second.keys,
        )

        self.assertEqual(initiator, responder)
        self.assertNotEqual(initiator.i2r, initiator.r2i)

        self.assertEqual(len(initiator.i2r), 32)
        self.assertEqual(len(initiator.r2i), 32)

    def test_16_no_kem_operations(self):

        with (
            patch.object(
                self.adapter,
                "generate_ephemeral",
                side_effect=AssertionError("Unexpected keygen"),
            ),
            patch.object(
                self.adapter,
                "encapsulate",
                side_effect=AssertionError("Unexpected encapsulation"),
            ),
            patch.object(
                self.adapter,
                "decapsulate",
                side_effect=AssertionError("Unexpected decapsulation"),
            ),
            patch.object(
                self.adapter,
                "destroy_ephemeral",
                side_effect=AssertionError("Unexpected destruction"),
            ),
        ):
            self.build()


if __name__ == "__main__":
    unittest.main()
