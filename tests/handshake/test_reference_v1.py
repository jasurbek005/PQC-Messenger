import json
import unittest

from pathlib import Path

import reference_v1 as ref


class ReferenceTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.v = ref.build_fixture()

    def raw(self, name):
        return bytes.fromhex(self.v[name])

    def test_saved_fixture(self):
        path = Path(__file__).with_name(
            "vectors_v1.json"
        )

        self.assertEqual(
            json.loads(path.read_text()),
            self.v
        )

    def test_determinism(self):
        self.assertEqual(
            ref.build_fixture(), self.v
        )

    def test_previous_known_values(self):
        expected = {
            "mac_r":
                "fc8bb150bb1524b4e879362f7f5e0dc97"
                "60d060d30b20791414976d2c4f3996c",
            "mac_i":
                "fd58c9c91722dea01b08ee5142d6d1dce"
                "a81120ad54bc943bb5e701ea6c5b26d",
            "mac_a":
                "f14875fd10c127d21065e4d7940c65ace"
                "0be3ff8e57880e3c233e82d76dc595d",
            "th5":
                "1006c9c2c41f805e4780e506acf47d72"
                "0d4dcbdc23bd5a882229d745bbc106ed"
                "0b6d8af322e46e863f0e9911b6be1f30"
                "6484ac0eaa85a4148ac4049d72a66603",
            "application_root":
                "d9e582bdc670e97e3c803ca18cd0fdb78"
                "5abc9bc7adb106b1d3256ee4278925c",
            "i2r":
                "2202cd41004775769d5897682488d9df"
                "378edc89b9d08a0de112cfdc3c1926f0",
            "r2i":
                "44817f187f95d9315ddd1c9688fa7cf0"
                "b8a33b3ef5e2c19220efb41e619e7e70",
            "session_id":
                "767568c91eb4f6d5e58f01d9bce04548"
                "c9e50520356d6ad1518f76dd41d5c83e"
        }

        for name, value in expected.items():
            with self.subTest(name=name):
                self.assertEqual(
                    self.v[name], value
                )

    def test_canonical_messages(self):
        for kind in ref.SIZES:
            message = self.raw(f"m{kind}")

            self.assertEqual(
                ref.parse_message(message, kind),
                message
            )

    def test_handshake_ids(self):
        for kind in ref.SIZES:
            self.assertEqual(
                self.raw(f"m{kind}")[12:44],
                self.raw("handshake_id")
            )

    def test_truncated_messages(self):
        for kind in ref.SIZES:
            message = self.raw(f"m{kind}")

            for size in range(len(message)):
                with self.assertRaises(ValueError):
                    ref.parse_message(
                        message[:size], kind
                    )

    def test_trailing_bytes(self):
        for kind in ref.SIZES:
            message = self.raw(f"m{kind}")

            for value in range(256):
                with self.assertRaises(ValueError):
                    ref.parse_message(
                        message + bytes([value]),
                        kind
                    )

    def test_header_mutations(self):
        for kind in ref.SIZES:
            message = self.raw(f"m{kind}")

            for offset in range(12):
                for bit in range(8):
                    changed = bytearray(message)
                    changed[offset] ^= 1 << bit

                    with self.assertRaises(ValueError):
                        ref.parse_message(
                            changed, kind
                        )

    def test_type_substitution(self):
        for kind in ref.SIZES:
            message = self.raw(f"m{kind}")

            for other in ref.SIZES:
                if kind != other:
                    with self.assertRaises(ValueError):
                        ref.parse_message(
                            message, other
                        )

    def test_confirmation_macs(self):
        cases = [
            (
                "confirm_responder",
                self.raw("th2"),
                "mac_r"
            ),
            (
                "confirm_initiator",
                self.raw("th3") +
                self.raw("m3")[:44],
                "mac_i"
            ),
            (
                "ack_responder",
                self.raw("th4") +
                self.raw("m4")[:44],
                "mac_a"
            )
        ]

        for name, data, tag_name in cases:
            key = self.raw(name)
            tag = self.raw(tag_name)

            self.assertTrue(
                ref.verify_mac(key, data, tag)
            )

            for offset in range(32):
                for bit in range(8):
                    changed = bytearray(tag)
                    changed[offset] ^= 1 << bit

                    self.assertFalse(
                        ref.verify_mac(
                            key, data, changed
                        )
                    )

    def test_reserved_key_ids(self):
        for key_id in range(256):
            if key_id not in range(1, 7):
                with self.assertRaises(ValueError):
                    ref.info(
                        key_id, self.raw("th2")
                    )

    def test_key_separation(self):
        names = [
            "confirm_responder",
            "confirm_initiator",
            "ack_responder",
            "application_root",
            "i2r",
            "r2i"
        ]

        keys = {self.raw(name) for name in names}

        self.assertEqual(len(keys), 6)

        for key in keys:
            self.assertEqual(len(key), 32)

    def test_session_id(self):
        sid = self.v["session_id"]

        self.assertRegex(
            sid, r"^[0-9a-f]{64}$"
        )

        self.assertEqual(
            sid,
            ref.session_id(self.raw("th5"))
        )

    def test_hkdf_rfc5869(self):
        prk = ref.extract(
            bytes(range(13)),
            bytes.fromhex("0b" * 22)
        )

        self.assertEqual(
            prk.hex(),
            "077709362c2e32df0ddc3f0dc47bba63"
            "90b6c73bb50f9c3122ec844ad7c2b3e5"
        )

        okm = ref.expand(
            prk,
            bytes(range(0xf0, 0xfa)),
            42
        )

        self.assertEqual(
            okm.hex(),
            "3cb25f25faacd57a90434f64d0362f2a"
            "2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
            "34007208d5b887185865"
        )

    def test_invalid_hkdf_lengths(self):
        for length in (-1, 0, 8161):
            with self.assertRaises(ValueError):
                ref.expand(
                    self.raw("prk"), b"", length
                )

    def test_invalid_transcript_stage(self):
        for stage in (0, 6, 255):
            with self.assertRaises(ValueError):
                ref.transcript(stage, b"")

    def test_invalid_transcript_length(self):
        for stage in range(1, 6):
            with self.assertRaises(ValueError):
                ref.transcript(stage, b"")


if __name__ == "__main__":
    unittest.main(verbosity=2)
