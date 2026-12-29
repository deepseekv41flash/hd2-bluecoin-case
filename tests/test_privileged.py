from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hd2bluecoin import _privileged as priv
from hd2bluecoin.constants import API_HOST, HOSTS_MARKER


class PrivilegedHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hd2bc-priv-")
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "capture"
        self.cert_dir = self.home / "certs"
        self.cert_dir.mkdir(parents=True)
        self.anchor_cer = self.cert_dir / "anchor.cer"
        self.anchor_pem = self.cert_dir / "anchor.pem"
        self.anchor_cer.write_bytes(b"synthetic-ca-certificate-bytes")
        self.anchor_pem.write_bytes(b"synthetic-ca-pem")
        self.sha = hashlib.sha256(self.anchor_cer.read_bytes()).hexdigest()
        self.thumb = "A" * 40
        self.ip = "192.168.10.20"
        self.hosts = self.tmp / "hosts"
        self.original_hosts = b"# synthetic hosts header\r\n127.0.0.1 localhost\r\n"
        self.hosts.write_bytes(self.original_hosts)
        self.state_file = self.home / "state.json"
        self.state = {
            "version": 1,
            "api_host": API_HOST,
            "marker": HOSTS_MARKER,
            "listen_ip": self.ip,
            "hosts_line": f"{self.ip} {API_HOST} {HOSTS_MARKER}",
            "cert_dir": str(self.cert_dir),
            "anchor_cer": str(self.anchor_cer),
            "anchor_pem": str(self.anchor_pem),
            "ca_thumbprint": self.thumb,
            "ca_sha256": self.sha,
        }
        self._write_state(self.state)
        self.env = mock.patch.dict(os.environ, {"HD2_BLUECOIN_CAPTURE_DIR": str(self.home)})
        self.env.start()
        self.hosts_patch = mock.patch.object(priv, "system_hosts_path", return_value=self.hosts)
        self.hosts_patch.start()

    def tearDown(self) -> None:
        self.hosts_patch.stop()
        self.env.stop()
        self._tmp.cleanup()

    def _write_state(self, state: dict) -> None:
        self.state_file.write_text(json.dumps(state), encoding="utf-8")

    def _validated(self) -> dict:
        return priv._validate_state(self.state_file)

    def test_state_validation_accepts_well_formed_state_and_rejects_tampering(self) -> None:
        state = self._validated()
        self.assertEqual(state["_thumbprint"], self.thumb)
        bad_cases = {
            "host": {"api_host": "evil.example"},
            "marker": {"marker": "# other"},
            "listen": {"listen_ip": "127.0.0.1"},
            "listen_line_mismatch": {"hosts_line": "192.168.10.21 " + API_HOST + " " + HOSTS_MARKER},
            "thumb": {"ca_thumbprint": "not-a-thumb"},
            "sha": {"ca_sha256": "bad"},
            "anchor_name": {"anchor_cer": str(self.cert_dir / "other.cer")},
            "outside": {"cert_dir": str(self.tmp / "outside"), "anchor_cer": str(self.tmp / "outside" / "anchor.cer"), "anchor_pem": str(self.tmp / "outside" / "anchor.pem")},
        }
        for name, changes in bad_cases.items():
            with self.subTest(case=name):
                state = copy.deepcopy(self.state)
                state.update(changes)
                self._write_state(state)
                with self.assertRaises(priv.PrivilegedError):
                    self._validated()
        outside_state = self.tmp / "outside-state.json"
        outside_state.write_text(json.dumps(self.state), encoding="utf-8")
        with self.assertRaises(priv.PrivilegedError):
            priv._validate_state(outside_state)

    def test_arm_then_disarm_roundtrip_restores_hosts_and_removes_cert(self) -> None:
        with mock.patch.object(priv, "_install_root_ca") as install, mock.patch.object(priv, "_remove_root_ca", return_value=True) as remove:
            armed = priv._arm(self._validated())
            self.assertTrue(armed["ok"])
            install.assert_called_once()
            text = self.hosts.read_text(encoding="latin-1")
            self.assertEqual(len(priv.active_api_mappings(text, API_HOST)), 1)
            self.assertIn(f"{self.ip} {API_HOST} {HOSTS_MARKER}", text)
            self.assertTrue((self.home / "hosts.original.bak").exists())
            self.assertEqual((self.home / "hosts.original.bak").read_bytes(), self.original_hosts)

            disarmed = priv._disarm(self._validated())
            self.assertTrue(disarmed["ok"])
            self.assertTrue(disarmed["hosts_clean"])
            self.assertTrue(disarmed["cert_removed"])
            remove.assert_called_once_with(self.thumb)
            self.assertEqual(self.hosts.read_bytes(), self.original_hosts)
            self.assertFalse((self.home / "hosts.original.bak").exists())

    def test_arm_refuses_existing_active_mapping(self) -> None:
        existing = ("10.9.9.9 " + API_HOST + " # other-tool\r\n").encode()
        self.hosts.write_bytes(self.original_hosts + existing)
        with mock.patch.object(priv, "_install_root_ca") as install:
            with self.assertRaises(priv.PrivilegedError):
                priv._arm(self._validated())
            install.assert_not_called()
        self.assertEqual(self.hosts.read_bytes(), self.original_hosts + existing)

    def test_arm_rolls_back_cert_when_hosts_write_fails(self) -> None:
        with mock.patch.object(priv, "_install_root_ca") as install, \
             mock.patch.object(priv, "_remove_root_ca", return_value=True) as remove, \
             mock.patch.object(priv, "_write_hosts", side_effect=priv.PrivilegedError("synthetic write failure")):
            with self.assertRaises(priv.PrivilegedError):
                priv._arm(self._validated())
            install.assert_called_once()
            remove.assert_called_once_with(self.thumb)
        self.assertEqual(self.hosts.read_bytes(), self.original_hosts)

    def test_disarm_leaves_cert_when_another_active_mapping_remains(self) -> None:
        other = ("10.8.8.8 " + API_HOST + " # other-tool\r\n").encode()
        own = (f"{self.ip} {API_HOST} {HOSTS_MARKER}\r\n").encode()
        self.hosts.write_bytes(self.original_hosts + other + own)
        with mock.patch.object(priv, "_remove_root_ca") as remove:
            result = priv._disarm(self._validated())
            remove.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertFalse(result["hosts_clean"])
        self.assertFalse(result["cert_removed"])
        remaining = self.hosts.read_bytes()
        self.assertNotIn(HOSTS_MARKER.encode(), remaining)
        self.assertIn(other.rstrip(b"\r\n"), remaining)

    def test_write_result_restricted_to_capture_home(self) -> None:
        target = self.home / "privilege-result.json"
        priv._write_result(target, {"ok": True})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"ok": True})
        with self.assertRaises(priv.PrivilegedError):
            priv._write_result(self.tmp / "escape.json", {"ok": True})

    def test_digest_mismatch_rejected_before_elevated_actions(self) -> None:
        state = self._validated()
        self.anchor_cer.write_bytes(b"tampered")
        with mock.patch.object(priv, "_install_root_ca") as install:
            with self.assertRaises(priv.PrivilegedError):
                priv._arm(state)
            install.assert_not_called()


if __name__ == "__main__":
    unittest.main()
