from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import token_store

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/vault-token"))
OTHER_TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/vault-token-2"))


@unittest.skipUnless(os.name == "nt", "Windows DPAPI vault is Windows-only")
class TokenVaultTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hd2bc-vault-test-")
        self.addCleanup(self._tmp.cleanup)
        self.vault = Path(self._tmp.name) / "nested" / "session_vault.dat"

    def test_roundtrip_is_real_dpapi_and_file_contains_no_plaintext_token(self) -> None:
        saved = token_store.save_token(TOKEN, self.vault)
        self.assertEqual(saved, self.vault)
        self.assertEqual(token_store.load_token(self.vault), TOKEN)
        raw = self.vault.read_bytes()
        for forbidden in (TOKEN.encode("ascii"), base64.b64encode(TOKEN.encode("ascii")), TOKEN.encode("ascii").hex().encode("ascii")):
            self.assertNotIn(forbidden, raw)
        doc = json.loads(raw.decode("utf-8"))
        self.assertEqual(doc["version"], 1)
        self.assertEqual(doc["protection"], "windows-dpapi-current-user")
        self.assertNotIn("token", set(doc) - {"token_sha8", "token_encrypted"})
        self.assertEqual(set(doc), {"version", "protection", "saved_utc", "token_sha8", "token_encrypted"})
        meta = token_store.vault_metadata(self.vault)
        self.assertTrue(meta["exists"])
        self.assertTrue(meta["readable"])
        self.assertEqual(meta["token_sha8"], token_store.token_sha8(TOKEN))
        self.assertEqual(meta["protection"], "windows-dpapi-current-user")
        self.assertTrue(meta["saved_utc"])
        self.assertEqual([p.name for p in self.vault.parent.iterdir()], [self.vault.name])

    def test_overwrite_replaces_token_and_delete_is_idempotent(self) -> None:
        token_store.save_token(TOKEN, self.vault)
        token_store.save_token(OTHER_TOKEN, self.vault)
        self.assertEqual(token_store.load_token(self.vault), OTHER_TOKEN)
        self.assertEqual(token_store.vault_metadata(self.vault)["token_sha8"], token_store.token_sha8(OTHER_TOKEN))
        self.assertTrue(token_store.delete_token(self.vault))
        self.assertFalse(token_store.delete_token(self.vault))
        self.assertEqual(token_store.vault_metadata(self.vault), {"exists": False})
        with self.assertRaises(token_store.TokenStoreError):
            token_store.load_token(self.vault)

    def test_environment_override_is_the_default_vault_location(self) -> None:
        with mock.patch.dict(os.environ, {token_store.VAULT_ENV_OVERRIDE: str(self.vault)}):
            self.assertEqual(token_store.default_vault_file(), self.vault)
            token_store.save_token(TOKEN)
            self.assertTrue(self.vault.is_file())
            self.assertEqual(token_store.load_token(), TOKEN)
            self.assertTrue(token_store.delete_token())

    def test_save_refuses_invalid_tokens_without_touching_disk(self) -> None:
        for bad in ("", "not-a-token", TOKEN + "\n", TOKEN + " ", TOKEN[:-1], "session " + TOKEN, None, True):
            with self.subTest(bad=bad):
                with self.assertRaises(token_store.TokenStoreError) as ctx:
                    token_store.save_token(bad, self.vault)  # type: ignore[arg-type]
                self.assertNotIn(TOKEN, str(ctx.exception))
                self.assertFalse(self.vault.exists())

    def test_missing_malformed_truncated_and_unsupported_vaults_fail_closed(self) -> None:
        token_store.save_token(TOKEN, self.vault)
        good = self.vault.read_text(encoding="utf-8")
        cases = {
            "not json": "{truncated",
            "wrong version": json.dumps({**json.loads(good), "version": 2}),
            "wrong protection": json.dumps({**json.loads(good), "protection": "plaintext"}),
            "missing blob": json.dumps({k: v for k, v in json.loads(good).items() if k != "token_encrypted"}),
            "truncated blob": json.dumps({**json.loads(good), "token_encrypted": json.loads(good)["token_encrypted"][:16]}),
            "not base64": json.dumps({**json.loads(good), "token_encrypted": "***not-base64***"}),
            "tampered ciphertext": json.dumps({**json.loads(good), "token_encrypted": base64.b64encode(b"x" * 32).decode("ascii")}),
            "json list": "[]",
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.vault.write_text(text, encoding="utf-8")
                with self.assertRaises(token_store.TokenStoreError) as ctx:
                    token_store.load_token(self.vault)
                self.assertNotIn(TOKEN, str(ctx.exception))
        self.vault.write_text("{bad", encoding="utf-8")
        self.assertEqual(token_store.vault_metadata(self.vault), {"exists": True, "readable": False})
        self.assertFalse(token_store.vault_metadata(self.vault).get("token_sha8"))

    def test_tampered_metadata_integrity_check_fails_without_leaking_token(self) -> None:
        token_store.save_token(TOKEN, self.vault)
        doc = json.loads(self.vault.read_text(encoding="utf-8"))
        doc["token_sha8"] = "00000000"
        self.vault.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(token_store.TokenStoreError) as ctx:
            token_store.load_token(self.vault)
        self.assertIn("integrity", str(ctx.exception))
        self.assertNotIn(TOKEN, str(ctx.exception))
        doc["token_sha8"] = "not-a-sha"
        self.vault.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(token_store.TokenStoreError):
            token_store.load_token(self.vault)
        self.assertFalse(token_store.vault_metadata(self.vault)["readable"])

    def test_metadata_display_fields_are_bounded_and_type_checked(self) -> None:
        token_store.save_token(TOKEN, self.vault)
        doc = json.loads(self.vault.read_text(encoding="utf-8"))
        doc["saved_utc"] = { "unexpected": "object" }
        self.vault.write_text(json.dumps(doc), encoding="utf-8")
        meta = token_store.vault_metadata(self.vault)
        self.assertTrue(meta["readable"])
        self.assertNotIn("saved_utc", meta)
        self.assertEqual(token_store.load_token(self.vault), TOKEN)


if __name__ == "__main__":
    unittest.main()
