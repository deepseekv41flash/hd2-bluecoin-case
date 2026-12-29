from __future__ import annotations

import base64
import hashlib
import struct
import unittest

from hd2bluecoin import signing


# Synthetic, non-production regression vector shared with the research lab's
# signing tests. The keyblock is a deterministic byte pattern.
SYNTHETIC_UA = b"Synthetic-Rig/1.0 test-agent"
SYNTHETIC_CT = 1700000000123456
SYNTHETIC_KEY_ID = b"test"
SYNTHETIC_BLOCK = bytes((i * 37 + 11) & 255 for i in range(512))
SYNTHETIC_BODY = b'{"synthetic":"golden vector","n":42}'
EXPECTED_H0 = 0x06F4F85856B4FBDD
EXPECTED_K8 = 0x6985C1C1F5578014
EXPECTED_SIG = "MKGsfbCxvLTSzVv3U3IilGdtjtyqN9ewdOkBW4MhUEI="
EXPECTED_EMPTY_SIG = "TlU3WP46yy9zLqsFwqu7ZuF8pDsd0UoJBL0gpsZK29k="


class SigningTests(unittest.TestCase):
    def test_research_synthetic_vector(self) -> None:
        h0 = signing.custom_hash(SYNTHETIC_UA, len(SYNTHETIC_UA) * signing.HASH_MULTIPLIER)
        self.assertEqual(h0, EXPECTED_H0)
        self.assertEqual(signing.derive_k8(SYNTHETIC_UA, SYNTHETIC_CT), EXPECTED_K8)
        sig = signing.compute_signature(
            body=SYNTHETIC_BODY, ct=SYNTHETIC_CT, user_agent=SYNTHETIC_UA,
            key_id=SYNTHETIC_KEY_ID, keyblock=SYNTHETIC_BLOCK,
        )
        self.assertEqual(sig, EXPECTED_SIG)
        # Independent recomputation of the concatenated SHA-256 material.
        material = (
            SYNTHETIC_KEY_ID + struct.pack("<Q", EXPECTED_K8)
            + signing.xor_body(SYNTHETIC_BODY, EXPECTED_K8) + SYNTHETIC_BLOCK
        )
        self.assertEqual(sig, base64.b64encode(hashlib.sha256(material).digest()).decode())

    def test_empty_body_and_different_inputs(self) -> None:
        sig = signing.compute_signature(
            body=b"", ct=SYNTHETIC_CT, user_agent=SYNTHETIC_UA,
            key_id=SYNTHETIC_KEY_ID, keyblock=SYNTHETIC_BLOCK,
        )
        self.assertEqual(sig, EXPECTED_EMPTY_SIG)
        changed = signing.compute_signature(
            body=SYNTHETIC_BODY, ct=SYNTHETIC_CT + 100_000_000,
            user_agent=SYNTHETIC_UA, key_id=SYNTHETIC_KEY_ID, keyblock=SYNTHETIC_BLOCK,
        )
        self.assertNotEqual(sig, changed)
        self.assertEqual(len(sig), 44)
        self.assertTrue(sig.endswith("="))

    def test_xor_body_cycles_little_endian_key(self) -> None:
        key_bytes = struct.pack("<Q", EXPECTED_K8)
        body = bytes(range(21))
        xored = signing.xor_body(body, EXPECTED_K8)
        self.assertEqual(xored[:8], bytes(a ^ b for a, b in zip(body[:8], key_bytes)))
        self.assertEqual(xored[16:], bytes(a ^ b for a, b in zip(body[16:], key_bytes[:5])))
        self.assertEqual(signing.xor_body(xored, EXPECTED_K8), body)

    def test_invalid_inputs(self) -> None:
        common = dict(
            body=SYNTHETIC_BODY, ct=SYNTHETIC_CT, user_agent=SYNTHETIC_UA,
            key_id=SYNTHETIC_KEY_ID, keyblock=SYNTHETIC_BLOCK,
        )
        for bad_block in (b"", SYNTHETIC_BLOCK[:-1], SYNTHETIC_BLOCK + b"\0"):
            with self.subTest(block_len=len(bad_block)):
                with self.assertRaises(signing.SigningError):
                    signing.compute_signature(**{**common, "keyblock": bad_block})
        with self.assertRaises(TypeError):
            signing.compute_signature(**{**common, "keyblock": "x" * 512})  # type: ignore[arg-type]
        for bad_ct in (0, -1, 1 << 64, True, "1"):
            with self.assertRaises(signing.SigningError):
                signing.derive_k8(SYNTHETIC_UA, bad_ct)  # type: ignore[arg-type]
        with self.assertRaises(signing.SigningError):
            signing.compute_signature(**{**common, "key_id": "a\nb"})
        with self.assertRaises(signing.SigningError):
            signing.compute_signature(**{**common, "key_id": "\u00e9"})
        with self.assertRaises(signing.SigningError):
            signing.compute_signature(**{**common, "user_agent": "\u2603"})
        with self.assertRaises(signing.SigningError):
            signing.derive_k8(b"", SYNTHETIC_CT)

    def test_ct_now_is_unix_microseconds(self) -> None:
        value = signing.ct_now()
        self.assertIsInstance(value, int)
        self.assertGreater(value, 1_700_000_000_000_000)
        self.assertLess(value, 4_102_444_800_000_000)


if __name__ == "__main__":
    unittest.main()
