from __future__ import annotations

import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import gui_model as gm
from hd2bluecoin.capture import CaptureError, CaptureEvent
from hd2bluecoin.constants import API_HOST, HOSTS_MARKER
from hd2bluecoin.keyblock import KeyblockError

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/gui-model-session"))


class SanitizationTests(unittest.TestCase):
    def test_scrub_text_removes_token_uuid_auth_userprofile_and_external_ips(self) -> None:
        raw = (
            "Authorization: session " + TOKEN + "\n"
            "path C:\\Users\\Admin\\AppData\\Local\\x 192.168.1.20 and 127.0.0.1 and 203.0.113.10 uuid " + TOKEN
        )
        out = gm.scrub_text(raw, token=TOKEN)
        self.assertNotIn(TOKEN[:13], out)
        self.assertIn("Authorization: session <redacted>", out)
        self.assertIn("<USERPROFILE>", out)
        self.assertNotIn("Admin", out)
        self.assertIn("127.0.0.1", out)
        self.assertNotIn("192.168.1.20", out)
        self.assertNotIn("203.0.113.10", out)

    def test_sanitize_report_drops_signature_payload_hashes_and_account_fields(self) -> None:
        report = {
            "ok": True, "host": API_HOST, "path": "/api/Operation/Mission/ActivityV2", "method": "POST",
            "key_id": "t8w6", "keyblock_bytes": 512, "activity_total": 1, "requests_sent": 1,
            "reward_mix_id": 2254107389, "passes_requested": 1, "passes_completed": 1,
            "stopped_reason": None, "token_masked": "sha8=deadbeef", "ua_sha256": "ua-hash",
            "activities": [{
                "activity_id": 2140130854, "status": 200, "hash_status": "SignatureValid",
                "accepted": True, "rewarded": True, "elapsed_seconds": 0.1,
                "ct": 123456, "x_signature": "secret-signature", "request_payload": {"uniqueId": 99},
                "request_body_sha256": "req-hash", "response_bytes": 1, "response_sha256": "resp-hash",
                "network_error": "bad session " + TOKEN,
                "error_fields": {"message": "token " + TOKEN},
                "rewards": [{"mixId": 1, "amount": 2, "platformAccountId": "999"}],
            }],
        }
        out = gm.sanitize_report(report, token=TOKEN)
        assert out is not None
        text = json.dumps(out)
        for forbidden in ("secret-signature", "uniqueId", "req-hash", "resp-hash", "platformAccountId",
                          "ua_sha256", "token_masked", TOKEN, "x_signature", "request_payload"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(out["reward_mix_id"], 2254107389)
        self.assertEqual(out["activities"][0]["rewards"], [{"mixId": 1, "amount": 2}])
        self.assertEqual(out["activities"][0]["status"], 200)
        self.assertIn("<redacted-session>", out["activities"][0]["network_error"])
        self.assertIn("<redacted-session>", out["activities"][0]["error_fields"]["message"])

    def test_build_diagnostics_is_whitelisted_and_scrubbed(self) -> None:
        status = gm.ready_status("就绪", "on C:\\Users\\Admin\\x 10.1.2.3")
        events = [
            CaptureEvent("armed", "armed", {"timeout": 180.0, "token": TOKEN, "extra": "drop-me"}),
            CaptureEvent("error", "boom " + TOKEN, {
                "code": "timeout", "error_phase": "waiting", "hosts_clean": True,
                "cert_removed": True, "cleanup_complete": True, "extra": "drop-me",
            }),
        ]
        report = {
            "ok": True, "activity_total": 1, "requests_sent": 1, "stopped_reason": None,
            "activities": [{"activity_id": 1, "status": 200, "hash_status": "SignatureValid",
                            "accepted": True, "rewarded": True, "x_signature": "sig-secret",
                            "rewards": [{"mixId": 5, "amount": 6}]}],
        }
        error = CaptureError("failed " + TOKEN, code="timeout", phase="waiting", hosts_clean=True,
                             cert_removed=True, cleanup_complete=True)
        out = gm.build_diagnostics(
            version="0.2.0-rc.1", status=status, phase="capture_error", events=events,
            report=report, messages=["log " + TOKEN, "C:\\Users\\Admin\\x", "10.0.0.5"],
            token=TOKEN, capture_outcome={"token_sha8": "deadbeef", "hosts_clean": True},
            capture_error=error, cleanup_error=None,
        )
        text = json.dumps(out, ensure_ascii=False)
        for forbidden in (TOKEN, "sig-secret", "drop-me", "Admin", "10.0.0.5"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(out["schema"], "hd2bluecoin-diagnostics-v1")
        self.assertEqual(out["app_version"], "0.2.0-rc.1")
        self.assertEqual(out["events"][0]["data"], {"timeout": 180.0})
        self.assertEqual(out["events"][1]["data"]["code"], "timeout")
        self.assertNotIn("extra", out["events"][1]["data"])
        self.assertIn("<redacted-session>", out["capture"]["error"]["message"])
        self.assertEqual(out["capture"]["outcome"]["token_sha8"], "deadbeef")
        self.assertEqual(out["report"]["activities"][0]["rewards"], [{"mixId": 5, "amount": 6}])


class StatusInspectionTests(unittest.TestCase):
    def _status(self, *, hosts_text: str | None, state_present: bool, ca_present: bool | None):
        with tempfile.TemporaryDirectory(prefix="hd2bc-gui-status-") as td:
            root = Path(td)
            home = root / "capture"
            home.mkdir()
            if state_present:
                (home / "state.json").write_text("{}", encoding="utf-8")
            hosts = root / "hosts"
            if hosts_text is not None:
                hosts.write_bytes(hosts_text.encode("latin-1"))
            with mock.patch.object(gm, "capture_home", return_value=home), \
                 mock.patch.object(gm, "system_hosts_path", return_value=hosts), \
                 mock.patch.object(gm, "detect_capture_ca", return_value=ca_present):
                return gm.inspect_system_status()

    def test_clean_hosts_no_state_no_ca_is_ready(self) -> None:
        status = self._status(hosts_text="# hosts\r\n127.0.0.1 localhost\r\n", state_present=False, ca_present=False)
        self.assertEqual(status.level, "ready")
        self.assertTrue(status.can_capture)
        self.assertFalse(status.needs_cleanup)

    def test_state_present_requires_cleanup(self) -> None:
        status = self._status(hosts_text="clean", state_present=True, ca_present=True)
        self.assertEqual(status.level, "needs_cleanup")
        self.assertTrue(status.needs_cleanup)
        self.assertFalse(status.can_capture)

    def test_active_api_mapping_blocks(self) -> None:
        hosts = "192.168.10.20 " + API_HOST + " " + HOSTS_MARKER + "\r\n"
        status = self._status(hosts_text=hosts, state_present=False, ca_present=False)
        self.assertEqual(status.level, "blocked")
        self.assertFalse(status.can_capture)
        self.assertIn("其他映射", status.headline)

    def test_orphan_capture_ca_blocks(self) -> None:
        status = self._status(hosts_text="clean", state_present=False, ca_present=True)
        self.assertEqual(status.level, "blocked")
        self.assertIn("临时根证书", status.headline)
        self.assertFalse(status.can_capture)

    def test_unreadable_hosts_blocks(self) -> None:
        status = self._status(hosts_text=None, state_present=False, ca_present=False)
        self.assertEqual(status.level, "blocked")
        self.assertIn("hosts", status.headline)
        self.assertFalse(status.can_capture)

    def test_unknown_ca_detection_does_not_block_capture(self) -> None:
        status = self._status(hosts_text="clean", state_present=False, ca_present=None)
        self.assertEqual(status.level, "ready")
        self.assertTrue(status.can_capture)
        self.assertIsNone(status.ca_present)

    def test_detect_capture_ca_parses_certutil(self) -> None:
        proc = mock.Mock(returncode=0, stdout=b"Subject: CN=" + gm.CAPTURE_CA_SUBJECT.encode("ascii"))
        with mock.patch.object(gm.subprocess, "run", return_value=proc) as run:
            self.assertTrue(gm.detect_capture_ca())
        self.assertIn("-store", run.call_args.args[0])
        proc2 = mock.Mock(returncode=0, stdout=b"Subject: CN=Other")
        with mock.patch.object(gm.subprocess, "run", return_value=proc2):
            self.assertFalse(gm.detect_capture_ca())
        with mock.patch.object(gm.subprocess, "run", side_effect=OSError("missing")):
            self.assertIsNone(gm.detect_capture_ca())


class ErrorTranslationTests(unittest.TestCase):
    def test_every_guide_code_has_nonempty_headline_and_detail(self) -> None:
        for code, (headline, detail) in gm.CAPTURE_ERROR_GUIDE.items():
            with self.subTest(code=code):
                self.assertTrue(headline)
                self.assertTrue(detail)
                err = CaptureError("raw detail", code=code)
                self.assertEqual(gm.explain_capture_error(err), (headline, detail))

    def test_capture_error_incomplete_cleanup_adds_warning(self) -> None:
        err = CaptureError("x", code="timeout", cleanup_complete=False)
        _, detail = gm.explain_capture_error(err)
        self.assertIn("清理尚未完成", detail)
        _, detail2 = gm.explain_capture_error(CaptureError("x", code="hosts_cleanup_failed", cleanup_complete=False))
        self.assertEqual(detail2.count("清理尚未完成"), 0)

    def test_activity_failure_hints(self) -> None:
        self.assertIn("401", gm.activity_failure_hint({"status": 401, "accepted": False}))
        self.assertIn("重新抓取", gm.activity_failure_hint({"status": 401, "accepted": False}))
        self.assertIn("SignatureInvalid", gm.activity_failure_hint({
            "status": 422, "accepted": False, "hash_status": "SignatureInvalid"}))
        self.assertIn("404", gm.activity_failure_hint({"status": 404, "accepted": False}))
        self.assertIn("网络/TLS", gm.activity_failure_hint({"status": None, "network_error": "timeout"}))
        self.assertIn("没有奖励", gm.activity_failure_hint({"status": 200, "accepted": True, "rewarded": False}))
        self.assertIn("HashStatus", gm.activity_failure_hint({"status": 200, "accepted": False, "hash_status": None}))
        self.assertIn("429", gm.activity_failure_hint({"status": 429, "accepted": False}))

    def test_stopped_reason_summary(self) -> None:
        ok = {"stopped_reason": None, "activities": []}
        self.assertIn("本次计划所需的 1 条请求最终均被服务器接受", gm.describe_stopped_reason(ok))
        one = {"stopped_reason": None, "passes_requested": 1, "passes_completed": 1,
               "requests_sent": 1, "activity_total": 1, "activities": [{"activity_id": 2140130854}]}
        self.assertIn("本次计划所需的 1 条请求最终均被服务器接受", gm.describe_stopped_reason(one))
        report = {"stopped_reason": "no_rewards", "activities": [{"activity_id": 170839374, "status": 200, "accepted": True, "rewarded": False}]}
        text = gm.describe_stopped_reason(report)
        self.assertIn("没有奖励", text)
        self.assertIn("170839374", text)
        self.assertIn("剩余请求不会自动发送", text)

    def test_parse_send_plan_bounds_and_messages(self) -> None:
        self.assertEqual(gm.parse_send_plan(" 1 ", "5"), (1, 5.0))
        self.assertEqual(gm.parse_send_plan("20", "0"), (20, 0.0))
        self.assertEqual(gm.parse_send_plan("200", "0"), (200, 0.0))
        for passes_text, interval_text in ((0, 5), (201, 5), ("1.5", 5), ("x", 5),
                                           (1, -1), (1, 301), (1, "nan"), (1, "inf"), (1, "x")):
            with self.subTest(passes=passes_text, interval=interval_text):
                with self.assertRaises(ValueError):
                    gm.parse_send_plan(str(passes_text), str(interval_text))

    def test_send_error_guidance_points_to_retest_without_recapture(self) -> None:
        title, detail = gm.explain_send_error(RuntimeError("synthetic"))
        self.assertIn("发送过程意外中止", title)
        self.assertIn("没有自动再次请求", detail)
        self.assertIn("返回预演", detail)
        self.assertIn("无需重新抓取", detail)
        self.assertIn("重新抓取", detail)
        self.assertNotIn("保存脱敏诊断后重新开始抓取", detail)

    def test_parse_mode_send_plan_steady_burst_labels_and_validation(self) -> None:
        from hd2bluecoin import gui
        steady_label = dict(gui.SEND_MODE_OPTIONS)["steady"]
        burst_label = dict(gui.SEND_MODE_OPTIONS)["burst"]
        self.assertEqual(
            gm.parse_mode_send_plan(steady_label, "5", "25", "not-used", "not-used", "not-used"),
            {"mode": "steady", "passes": 5, "pass_interval": 25.0, "batch_size": None, "batch_count": None, "batch_cooldown": None},
        )
        # Burst base parameters are batch size and batch count; total rounds is derived and steady fields are ignored.
        self.assertEqual(
            gm.parse_mode_send_plan(burst_label, "not-used", "not-used", "2", "3", "65.5"),
            {"mode": "burst", "passes": 6, "pass_interval": None, "batch_size": 2, "batch_count": 3, "batch_cooldown": 65.5},
        )
        self.assertEqual(gm.parse_mode_send_plan("burst", "0", "invalid", "4", "5", "300")["passes"], 20)
        self.assertEqual(gm.parse_mode_send_plan("burst", "x", "x", "10", "20", "300")["passes"], 200)
        for mode in (None, "", "fast", "STORM"):
            with self.subTest(bad_mode=mode):
                with self.assertRaises(ValueError):
                    gm.parse_mode_send_plan(mode, "1", "25", "8", "2", "65")
        for batch_size in ("0", "21", "-1", "1.5", "x", "", "nan"):
            with self.subTest(batch_size=batch_size):
                with self.assertRaises(ValueError):
                    gm.parse_mode_send_plan("burst", "5", "25", batch_size, "2", "65")
        for batch_count in ("0", "201", "-1", "1.5", "x", "", "nan"):
            with self.subTest(batch_count=batch_count):
                with self.assertRaises(ValueError):
                    gm.parse_mode_send_plan("burst", "5", "25", "2", batch_count, "65")
        for batch_size, batch_count in (("3", "71"), ("9", "23"), ("19", "11")):
            with self.subTest(batch_size=batch_size, batch_count=batch_count):
                with self.assertRaises(ValueError) as ctx:
                    gm.parse_mode_send_plan("burst", "1", "25", batch_size, batch_count, "65")
                self.assertIn("不能超过 200 轮", str(ctx.exception))
        for cooldown in ("-0.1", "300.1", "nan", "inf", "x", ""):
            with self.subTest(cooldown=cooldown):
                with self.assertRaises(ValueError):
                    gm.parse_mode_send_plan("burst", "5", "25", "2", "2", cooldown)
        for passes, interval in (("0", "25"), ("201", "25"), ("1", "-1"), ("1", "301"), ("x", "25"), ("1", "nan")):
            with self.subTest(passes=passes, interval=interval):
                with self.assertRaises(ValueError):
                    gm.parse_mode_send_plan("steady", passes, interval, "invalid", "invalid", "invalid")

    def test_recovered_429_is_described_as_bounded_retry_not_immediate_stop(self) -> None:
        hint = gm.activity_failure_hint({"status": 429, "accepted": False})
        self.assertIn("默认会等待约65秒", hint)
        self.assertNotIn("不重试", hint)
        success = {
            "ok": True, "stopped_reason": None, "passes_requested": 3, "passes_completed": 3,
            "requests_sent": 4, "requests_succeeded": 3, "activity_total": 3,
            "rate_limited": True, "rate_limit_events": 1, "rate_limit_waits": 1,
            "activities": [{"activity_id": 2140130854, "status": 200, "accepted": True, "rewarded": True}],
        }
        text = gm.describe_stopped_reason(success)
        self.assertIn("3 轮全部完成", text)
        self.assertIn("最终均被服务器接受", text)
        self.assertIn("HTTP 429 共 1 次", text)
        self.assertIn("等待重试 1 次后完成", text)
        single = dict(success, passes_requested=1, passes_completed=1, requests_sent=2, requests_succeeded=1, activity_total=1)
        single_text = gm.describe_stopped_reason(single)
        self.assertIn("本次计划所需的 1 条请求最终均被服务器接受", single_text)
        self.assertIn("HTTP 429 共 1 次", single_text)

    def test_exhausted_or_later_failure_summary_counts_prior_429_retries(self) -> None:
        last = {"activity_id": 2140130854, "status": 429, "accepted": False, "rewarded": False, "retry_after": "12"}
        exhausted = {
            "ok": False, "stopped_reason": "rate_limited", "rate_limit_exhausted": True,
            "passes_requested": 3, "passes_completed": 1, "requests_sent": 5, "requests_succeeded": 1,
            "activity_total": 3, "rate_limited": True, "rate_limit_events": 4, "rate_limit_waits": 3,
            "max_rate_limit_retries": 3, "activities": [last],
        }
        text = gm.describe_stopped_reason(exhausted)
        self.assertIn("1/3", text)
        self.assertIn("触发服务器限流（HTTP 429）", text)
        self.assertIn("完成自动等待重试 3 次", text)
        self.assertIn("Retry-After：12", text)
        self.assertIn("后续轮次已停止", text)
        self.assertNotIn("没有重试", text)
        self.assertNotIn("未通过签名验证", text)
        zero = {**exhausted, "rate_limit_events": 1, "rate_limit_waits": 0, "max_rate_limit_retries": 0}
        zero_text = gm.describe_stopped_reason(zero)
        self.assertIn("完成自动等待重试 0 次", zero_text)
        later = {
            "ok": False, "stopped_reason": "not_accepted", "rate_limited": True,
            "passes_requested": 2, "passes_completed": 1, "requests_sent": 3, "requests_succeeded": 1,
            "rate_limit_events": 1, "rate_limit_waits": 1,
            "activities": [{"activity_id": 2140130854, "status": 422, "accepted": False, "rewarded": False}],
        }
        later_text = gm.describe_stopped_reason(later)
        self.assertIn("未通过签名验证", later_text)
        self.assertIn("完成自动等待重试 1 次", later_text)
        self.assertNotIn("没有重试", later_text)
        cancelled = {
            "ok": False, "stopped_reason": "cancelled", "cancelled": True, "rate_limited": True,
            "passes_requested": 4, "passes_completed": 1, "requests_sent": 2, "requests_succeeded": 1,
            "rate_limit_events": 1, "rate_limit_waits": 1,
            "activities": [{"activity_id": 2140130854, "status": 200, "accepted": True, "rewarded": True}],
        }
        cancelled_text = gm.describe_stopped_reason(cancelled)
        self.assertIn("已按请求停止", cancelled_text)
        self.assertIn("完成自动等待重试 1 次", cancelled_text)
        self.assertNotIn("没有重试", cancelled_text)

    def test_sanitize_report_preserves_retry_and_burst_aggregates(self) -> None:
        report = {
            "ok": True, "passes_requested": 5, "passes_completed": 5, "requests_sent": 6,
            "requests_succeeded": 5, "activity_total": 5, "send_mode": "burst", "batch_size": 2,
            "batch_cooldown_seconds": 65.0, "rate_limited": True, "rate_limit_events": 1,
            "rate_limit_waits": 1, "rate_limit_cooldown_seconds": 65.0, "max_rate_limit_retries": 3,
            "rate_limit_exhausted": False, "cooldowns": [{"kind": "rate_limit", "waited": True}],
            "activities": [{"activity_id": 2140130854, "pass_index": 1, "attempt": 2, "status": 200,
                            "accepted": True, "rewarded": True, "x_signature": "secret", "request_payload": {"x": 1}}],
        }
        out = gm.sanitize_report(report, token=TOKEN)
        assert out is not None
        for key in ("send_mode", "batch_size", "batch_cooldown_seconds", "requests_succeeded",
                    "rate_limit_exhausted", "rate_limit_events", "rate_limit_waits",
                    "rate_limit_cooldown_seconds", "max_rate_limit_retries"):
            self.assertEqual(out[key], report[key], key)
        self.assertEqual(out["activities"][0]["attempt"], 2)
        text = json.dumps(out)
        self.assertNotIn("secret", text)
        self.assertNotIn("x_signature", text)

    def test_multi_pass_stop_summary_for_429_and_cancel(self) -> None:
        limited = {
            "stopped_reason": "not_accepted", "passes_requested": 3, "passes_completed": 1,
            "rate_limited": True, "cancelled": False,
            "activities": [{"activity_id": 2140130854, "status": 429, "accepted": False,
                            "rewarded": False, "retry_after": "12"}],
        }
        text = gm.describe_stopped_reason(limited)
        self.assertIn("1/3", text)
        self.assertIn("HTTP 429", text)
        self.assertIn("Retry-After：12", text)
        self.assertIn("后续轮次已停止", text)
        cancelled = {
            "stopped_reason": "cancelled", "passes_requested": 4, "passes_completed": 2,
            "rate_limited": False, "cancelled": True,
            "activities": [{"activity_id": 1967761220, "status": 200, "accepted": True,
                            "rewarded": True, "hash_status": "SignatureValid"}],
        }
        text = gm.describe_stopped_reason(cancelled)
        self.assertIn("2/4", text)
        self.assertIn("已按请求停止", text)
        self.assertNotIn("：已停止，不补发", text)
        done = {"stopped_reason": None, "passes_requested": 2, "passes_completed": 2, "activities": []}
        self.assertIn("2 轮全部完成", gm.describe_stopped_reason(done))

    def test_sanitize_report_keeps_repeat_aggregates_without_secrets(self) -> None:
        report = {
            "ok": False, "passes_requested": 3, "passes_completed": 1, "pass_interval_seconds": 2.5,
            "rate_limited": True, "cancelled": False, "stopped_reason": "not_accepted",
            "reward_mix_id": 3608481516,
            "activities": [{"activity_id": 1967761220, "pass_index": 2, "status": 429,
                            "accepted": False, "rewarded": False, "retry_after": "12",
                            "x_signature": "sig-secret", "request_payload": {"uniqueId": 1}}],
        }
        out = gm.sanitize_report(report, token=TOKEN)
        assert out is not None
        self.assertEqual(out["reward_mix_id"], 3608481516)
        self.assertEqual(out["passes_requested"], 3)
        self.assertEqual(out["passes_completed"], 1)
        self.assertTrue(out["rate_limited"])
        self.assertEqual(out["activities"][0]["pass_index"], 2)
        self.assertEqual(out["activities"][0]["retry_after"], "12")
        text = json.dumps(out)
        self.assertNotIn("sig-secret", text)
        self.assertNotIn("uniqueId", text)
    def test_preview_error_translation(self) -> None:
        self.assertIn("helldivers2.exe", gm.explain_preview_error(gm.GameNotFoundError("x"))[1])
        mapped = gm.explain_preview_error(KeyblockError("legacy signing table RVA is not mapped in this executable"))
        self.assertIn("build 47662", mapped[1])
        self.assertIn("尚未适配", mapped[1])
        pe = gm.explain_preview_error(KeyblockError("expected a PE32+ (x64) executable"))
        self.assertIn("64 位", pe[0])
        self.assertIn("无法读取游戏 exe", gm.explain_preview_error(OSError("denied"))[0])

    def test_load_signing_material_auto_and_manual_paths(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-gui-exe-") as td:
            exe = Path(td) / "helldivers2.exe"
            exe.write_bytes(b"stub")
            block = bytes(range(256)) * 2
            with mock.patch.object(gm, "find_game_exe", return_value=exe), \
                 mock.patch.object(gm, "extract_legacy_keyblock", return_value=block) as extract:
                kb, found = gm.load_signing_material()
            self.assertEqual(kb, block)
            self.assertEqual(found, exe)
            extract.assert_called_once_with(exe)
            with mock.patch.object(gm, "find_game_exe", side_effect=AssertionError("should not auto-detect")), \
                 mock.patch.object(gm, "extract_legacy_keyblock", return_value=block):
                kb2, found2 = gm.load_signing_material(exe)
            self.assertEqual(kb2, block)
            self.assertEqual(found2, exe)
            with mock.patch.object(gm, "find_game_exe", return_value=None):
                with self.assertRaises(gm.GameNotFoundError):
                    gm.load_signing_material()
            with self.assertRaises(gm.GameNotFoundError):
                gm.load_signing_material(Path(td) / "missing.exe")

    def test_request_steam_launch_uses_game_uri(self) -> None:
        with mock.patch.object(gm.os, "startfile", create=True) as startfile:
            gm.request_steam_launch()
        startfile.assert_called_once_with("steam://rungameid/553850")


if __name__ == "__main__":
    unittest.main()
