from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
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

    def _fake_frozen_exe(self) -> Path:
        exe = self.tmp / "Portable App With Spaces" / "hd2-bluecoin.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"synthetic executable")
        return exe

    def test_firewall_rule_is_skipped_in_source_mode(self) -> None:
        with mock.patch.object(priv, "is_frozen", return_value=False), \
             mock.patch.object(priv, "_run_powershell") as run:
            self.assertIsNone(priv._ensure_firewall_rule())
            run.assert_not_called()

    def test_frozen_firewall_rule_targets_only_resolved_exe_with_narrow_scope(self) -> None:
        exe = self._fake_frozen_exe()
        resolved = str(exe.resolve())
        expected_name = priv._firewall_rule_name(resolved)
        self.assertTrue(expected_name.startswith(priv.FIREWALL_RULE_PREFIX + " "))
        self.assertEqual(len(expected_name.rsplit(" ", 1)[1]), 10)
        with mock.patch.object(priv, "is_frozen", return_value=True), \
             mock.patch.object(sys, "executable", str(exe)), \
             mock.patch.object(priv, "_run_powershell", return_value=(0, "")) as run:
            result = priv._ensure_firewall_rule()
        self.assertEqual(result, {"rule_name": expected_name, "program": resolved})
        run.assert_called_once_with(
            priv._FIREWALL_ADD_SCRIPT,
            extra_env={"HD2BC_FW_RULE_NAME": expected_name, "HD2BC_FW_PROGRAM": resolved},
        )
        self.assertEqual(priv.FIREWALL_GROUP, "HD2 BlueCoin Case")
        self.assertIn("New-NetFirewallRule", priv._FIREWALL_ADD_SCRIPT)
        self.assertIn("-Direction Inbound -Action Allow -Protocol TCP -LocalPort 443", priv._FIREWALL_ADD_SCRIPT)
        self.assertIn("-Program $program -Profile Any -Enabled True", priv._FIREWALL_ADD_SCRIPT)
        self.assertNotIn("UDP", priv._FIREWALL_ADD_SCRIPT)

    def test_firewall_rule_name_is_stable_and_path_specific(self) -> None:
        # The helper always passes an already-resolved executable path.  Do not
        # assume tempfile paths have no 8.3/symlink aliases (GitHub runners do):
        # abspath() here normalizes lexical segments, while _ensure resolves once.
        first = self._fake_frozen_exe().resolve()
        other = (self.tmp / "Other App" / "hd2-bluecoin.exe").resolve()
        with_dot_segment = str(first.parent) + os.sep + "." + os.sep + first.name
        self.assertEqual(priv._firewall_rule_name(str(first)), priv._firewall_rule_name(with_dot_segment))
        self.assertNotEqual(priv._firewall_rule_name(str(first)), priv._firewall_rule_name(str(other)))

    def test_firewall_rule_failure_attempts_cleanup_and_raises(self) -> None:
        exe = self._fake_frozen_exe()
        name = priv._firewall_rule_name(str(exe.resolve()))
        with mock.patch.object(priv, "is_frozen", return_value=True), \
             mock.patch.object(sys, "executable", str(exe)), \
             mock.patch.object(priv, "_run_powershell", side_effect=[(1, "Access is denied"), (0, "")]) as run:
            with self.assertRaises(priv.PrivilegedError) as ctx:
                priv._ensure_firewall_rule()
        self.assertIn("could not prepare Windows Firewall allow rule", str(ctx.exception))
        self.assertEqual(run.call_args_list[1], mock.call(priv._FIREWALL_DELETE_SCRIPT, extra_env={"HD2BC_FW_RULE_NAME": name}))

    def test_remove_firewall_rule_rejects_foreign_rule_names(self) -> None:
        with mock.patch.object(priv, "_run_powershell") as run:
            for bad in ("", "Windows Defender Firewall", priv.FIREWALL_RULE_PREFIX, priv.FIREWALL_RULE_PREFIX + "x"):
                with self.subTest(name=bad):
                    with self.assertRaises(priv.PrivilegedError):
                        priv._remove_firewall_rule(bad)
            run.assert_not_called()

    def test_powershell_runner_merges_environment_and_hides_window(self) -> None:
        completed = SimpleNamespace(returncode=0, stdout=b"ok")
        with mock.patch.dict(os.environ, {"HD2BC_TEST_PARENT": "present"}), \
             mock.patch.object(priv.subprocess, "run", return_value=completed) as run:
            code, out = priv._run_powershell("Write-Output test", extra_env={"HD2BC_FW_PROGRAM": "C:\\Apps With Spaces\\app.exe"})
        self.assertEqual((code, out), (0, "ok"))
        args, kwargs = run.call_args
        command = args[0]
        self.assertTrue(command[0].lower().endswith("powershell.exe"))
        for flag in ("-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command"):
            self.assertIn(flag, command)
        self.assertEqual(command[-1], "Write-Output test")
        self.assertEqual(kwargs["env"]["HD2BC_FW_PROGRAM"], "C:\\Apps With Spaces\\app.exe")
        self.assertEqual(kwargs["env"]["HD2BC_TEST_PARENT"], "present")
        self.assertEqual(kwargs["creationflags"], 0x08000000)
        self.assertFalse(kwargs["check"])

    def test_frozen_arm_adds_rule_before_ca_and_hosts_and_reports_it(self) -> None:
        exe = self._fake_frozen_exe()
        name = priv._firewall_rule_name(str(exe.resolve()))
        order: list[str] = []
        original_write = priv._write_hosts

        def record_powershell(script, *, extra_env, timeout=40.0):
            order.append("firewall-add" if script == priv._FIREWALL_ADD_SCRIPT else "firewall-delete")
            return 0, ""

        def record_hosts(path, data):
            order.append("hosts")
            return original_write(path, data)

        with mock.patch.object(priv, "is_frozen", return_value=True), \
             mock.patch.object(priv.sys, "executable", str(exe)), \
             mock.patch.object(priv, "_run_powershell", side_effect=record_powershell) as run, \
             mock.patch.object(priv, "_install_root_ca", side_effect=lambda _p: order.append("ca")), \
             mock.patch.object(priv, "_write_hosts", side_effect=record_hosts):
            armed = priv._arm(self._validated())
        self.assertTrue(armed["ok"])
        self.assertTrue(armed["firewall_rule_added"])
        self.assertEqual(armed["firewall_rule_name"], name)
        self.assertEqual(order, ["firewall-add", "ca", "hosts"])
        self.assertEqual(run.call_args.kwargs["extra_env"]["HD2BC_FW_PROGRAM"], str(exe.resolve()))

    def test_frozen_arm_rolls_back_rule_when_later_step_fails(self) -> None:
        exe = self._fake_frozen_exe()
        name = priv._firewall_rule_name(str(exe.resolve()))
        calls: list[tuple[str, dict]] = []

        def fake_powershell(script, *, extra_env, timeout=40.0):
            calls.append((script, dict(extra_env)))
            return 0, ""

        with mock.patch.object(priv, "is_frozen", return_value=True), \
             mock.patch.object(priv.sys, "executable", str(exe)), \
             mock.patch.object(priv, "_run_powershell", side_effect=fake_powershell), \
             mock.patch.object(priv, "_install_root_ca", side_effect=priv.PrivilegedError("synthetic CA store failure")), \
             mock.patch.object(priv, "_remove_root_ca") as remove_ca:
            with self.assertRaises(priv.PrivilegedError) as ctx:
                priv._arm(self._validated())
        self.assertIn("synthetic CA store failure", str(ctx.exception))
        self.assertEqual([script for script, _ in calls], [priv._FIREWALL_ADD_SCRIPT, priv._FIREWALL_DELETE_SCRIPT])
        self.assertEqual(calls[1][1], {"HD2BC_FW_RULE_NAME": name})
        remove_ca.assert_not_called()
        self.assertEqual(self.hosts.read_bytes(), self.original_hosts)


if __name__ == "__main__":
    unittest.main()
