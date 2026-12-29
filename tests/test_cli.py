from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import cli, client

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/cli-session"))
BLOCK = bytes((i * 17 + 3) & 255 for i in range(512))


def activity_result(activity_id: int) -> dict:
    return {
        "activity_id": activity_id,
        "status": 200,
        "hash_status": "SignatureValid",
        "accepted": True,
        "rewarded": True,
        "rewards": [{"mixId": 2254107389, "amount": 10}],
        "ct": 1700000000123456,
        "x_signature": "synthetic-signature-not-real",
        "request_payload": {"activityId32": activity_id},
        "request_body_sha256": "0" * 64,
        "response_bytes": 123,
        "response_sha256": "1" * 64,
        "elapsed_seconds": 0.1,
        "network_error": None,
    }


def sample_report(*, ok: bool = True) -> dict:
    return {
        "ok": ok,
        "host": client.HOST,
        "path": client.ACTIVITY_PATH,
        "method": "POST",
        "token_masked": f"<session UUID, 36 chars, sha8={client.token_sha8(TOKEN)}>",
        "key_id": client.LEGACY_KEY_ID,
        "ua_sha256": hashlib.sha256(client.LEGACY_UA.encode()).hexdigest(),
        "keyblock_bytes": 512,
        "activity_total": 3,
        "requests_sent": 3 if ok else 1,
        "activities": [activity_result(activity_id) for activity_id in client.KNOWN_ACTIVITIES[: (3 if ok else 1)]],
        "stopped_reason": None if ok else "not_accepted",
    }


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="hd2bluecoin-test-")
        self.tmp = Path(self._tmp.name)
        self.token_file = self.tmp / "session_token.txt"
        self.token_file.write_text(TOKEN + "\n", encoding="ascii")
        self.block_file = self.tmp / "synthetic_block.bin"
        self.block_file.write_bytes(BLOCK)
        self.base = ["redeem", "--token-file", str(self.token_file), "--keyblock-file", str(self.block_file)]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, args: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(args)
        return rc, out.getvalue(), err.getvalue()

    def test_dry_run_is_default_and_never_calls_redeem(self) -> None:
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")) as fake:
            rc, out, err = self.run_cli(self.base)
        self.assertEqual(rc, 0, err)
        fake.assert_not_called()
        self.assertEqual(err, "")
        self.assertIn("DRY-RUN: nothing was sent", out)
        self.assertIn("activityId32=2140130854", out)
        self.assertIn("activityId32=170839374", out)
        self.assertIn("activityId32=1967761220", out)
        self.assertIn("at most 3 requests", out)
        self.assertIn("sha8=" + hashlib.sha256(TOKEN.encode()).hexdigest()[:8], out)
        self.assertNotIn(TOKEN, out)
        self.assertNotIn(BLOCK.hex(), out)
        self.assertNotIn(TOKEN, err)

    def test_dry_run_json_plan_is_sanitized(self) -> None:
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--json"])
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["mode"], "dry-run")
        self.assertEqual(plan["activities"], list(client.KNOWN_ACTIVITIES))
        self.assertEqual(plan["max_requests"], 3)
        self.assertEqual(plan["keyblock_bytes"], 512)
        self.assertNotIn(TOKEN, out)
        self.assertNotIn(BLOCK.hex(), out)
        self.assertNotIn("keyblock_file", plan)

    def test_confirm_sends_once_with_expected_kwargs_and_writes_sanitized_report(self) -> None:
        report = sample_report(ok=True)
        out_file = self.tmp / "results" / "run.json"
        with mock.patch.object(cli, "redeem_passes", return_value=report) as fake:
            rc, out, err = self.run_cli([*self.base, "--confirm-send", "--out", str(out_file), "--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(err, "")
        fake.assert_called_once()
        kwargs = fake.call_args.kwargs
        self.assertEqual(kwargs["token"], TOKEN)
        self.assertEqual(kwargs["keyblock"], BLOCK)
        self.assertEqual(kwargs["ua"], client.LEGACY_UA)
        self.assertEqual(kwargs["key_id"], client.LEGACY_KEY_ID)
        self.assertEqual(kwargs["timeout"], 20.0)
        self.assertEqual(kwargs["delay"], client.DEFAULT_DELAY_SECONDS)
        self.assertEqual(kwargs["passes"], 1)
        self.assertEqual(kwargs["pass_interval"], client.DEFAULT_PASS_INTERVAL_SECONDS)
        parsed = json.loads(out)
        self.assertEqual(parsed, report)
        saved = out_file.read_text(encoding="utf-8")
        self.assertEqual(json.loads(saved), report)
        for text in (out, saved):
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(BLOCK.hex(), text)
        self.assertNotIn("One pass finished", out)  # JSON mode stays machine-readable

    def test_confirm_human_output_and_failure_exit_one(self) -> None:
        report = sample_report(ok=False)
        report["activities"][0]["status"] = 401
        report["activities"][0]["accepted"] = False
        report["activities"][0]["rewarded"] = False
        report["activities"][0]["rewards"] = []
        report["activities"][0]["hash_status"] = None
        with mock.patch.object(cli, "redeem_passes", return_value=report) as fake:
            rc, out, err = self.run_cli([*self.base, "--confirm-send"])
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        fake.assert_called_once()
        self.assertIn("requests   : 1/3 sent", out)
        self.assertIn("status=401", out)
        self.assertIn("stopped    : not_accepted", out)
        self.assertIn("result     : ok=False", out)
        self.assertIn("One pass finished", out)
        self.assertNotIn(TOKEN, out)

    def test_confirm_without_confirm_flag_never_calls_redeem(self) -> None:
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")) as fake:
            rc, out, _ = self.run_cli(self.base)
        self.assertEqual(rc, 0)
        fake.assert_not_called()
        self.assertIn("DRY-RUN", out)

    def test_invalid_inputs_exit_two_before_sending(self) -> None:
        bad_token = self.tmp / "bad_token.txt"
        bad_token.write_text("not a token", encoding="ascii")
        bad_block = self.tmp / "short.bin"
        bad_block.write_bytes(b"short")
        cases = [
            (["redeem", "--token-file", str(self.tmp / "missing.txt"), "--keyblock-file", str(self.block_file)], "error:"),
            (["redeem", "--token-file", str(bad_token), "--keyblock-file", str(self.block_file)], "token file must contain"),
            (["redeem", "--token-file", str(self.token_file), "--keyblock-file", str(bad_block)], "keyblock file must be 512 bytes"),
            ([*self.base, "--delay", "31"], "delay must be"),
            ([*self.base, "--delay", "-1"], "delay must be"),
            ([*self.base, "--timeout", "0"], "timeout must be"),
            ([*self.base, "--passes", "0"], "passes must be"),
            ([*self.base, "--passes", "21"], "passes must be"),
            ([*self.base, "--pass-interval", "-1"], "pass interval must be"),
            ([*self.base, "--pass-interval", "301"], "pass interval must be"),
            ([*self.base, "--ua", "bad\nua"], "UA must not contain newlines"),
            ([*self.base, "--key-id", "bad\nid"], "key_id must not contain newlines"),
        ]
        for args, expected in cases:
            with self.subTest(expected=expected):
                with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")):
                    rc, out, err = self.run_cli(args)
                self.assertEqual(rc, 2)
                self.assertIn(expected, err)
                self.assertNotIn(TOKEN, out + err)
                self.assertNotIn(BLOCK.hex(), out + err)

    def test_explicit_exe_path_resolution_and_missing_file(self) -> None:
        with mock.patch.object(cli, "extract_legacy_keyblock", return_value=BLOCK) as fake:
            rc, _, err = self.run_cli(["redeem", "--token-file", str(self.token_file), "--exe", str(self.tmp / "synthetic.exe")])
        self.assertEqual(rc, 0, err)
        fake.assert_called_once()
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")):
            rc, _, err = self.run_cli(["redeem", "--token-file", str(self.token_file), "--exe", str(self.tmp / "missing.exe")])
        self.assertEqual(rc, 2)
        self.assertIn("error:", err)

    def test_auto_detect_failure_has_actionable_message(self) -> None:
        with mock.patch.object(cli, "find_game_exe", return_value=None):
            with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")):
                rc, _, err = self.run_cli(["redeem", "--token-file", str(self.token_file)])
        self.assertEqual(rc, 2)
        self.assertIn("could not auto-detect helldivers2.exe", err)
        self.assertIn("--exe", err)

    def test_write_report_failure_is_warning_not_fake_success(self) -> None:
        report = sample_report(ok=True)
        bad_out = self.tmp / "existing-file-parent"
        bad_out.write_text("file, not directory", encoding="utf-8")
        with mock.patch.object(cli, "redeem_passes", return_value=report):
            rc, out, err = self.run_cli([*self.base, "--confirm-send", "--out", str(bad_out / "run.json")])
        self.assertEqual(rc, 0)
        self.assertIn("warning: run completed but sanitized report could not be written", err)
        self.assertIn("result     : ok=True", out)

    def test_capture_command_saves_private_token_and_never_displays_it(self) -> None:
        out_file = self.tmp / "captured" / "session_token.txt"
        with mock.patch.object(cli, "capture_token", return_value=TOKEN) as fake:
            rc, out, err = self.run_cli([
                "capture", "--out", str(out_file), "--timeout", "30",
                "--launch-game", "--listen-ip", "10.1.2.3", "--crl-port", "18080",
            ])
        self.assertEqual(rc, 0, err)
        self.assertEqual(err, "")
        fake.assert_called_once_with(timeout=30.0, launch_game=True, listen_ip="10.1.2.3", crl_port=18080)
        self.assertEqual(out_file.read_text(encoding="ascii"), TOKEN + "\n")
        self.assertNotIn(TOKEN, out)
        self.assertIn("sha8=" + hashlib.sha256(TOKEN.encode()).hexdigest()[:8], out)
        self.assertIn("session token saved (not displayed)", out)
        self.assertIn("redeem --token-file", out)

    def test_capture_failure_exits_one_and_writes_no_token(self) -> None:
        out_file = self.tmp / "should-not-exist.txt"
        with mock.patch.object(cli, "capture_token", side_effect=cli.CaptureError("synthetic capture failure")):
            rc, out, err = self.run_cli(["capture", "--out", str(out_file)])
        self.assertEqual(rc, 1)
        self.assertIn("capture failed: synthetic capture failure", err)
        self.assertNotIn(TOKEN, out + err)
        self.assertFalse(out_file.exists())

    def test_capture_refuses_output_inside_package_tree(self) -> None:
        repo = Path(cli.__file__).resolve().parent.parent
        bad_out = repo / ("private-capture-test-" + uuid.uuid4().hex + ".txt")
        with mock.patch.object(cli, "capture_token", side_effect=AssertionError("must not capture")):
            rc, out, err = self.run_cli(["capture", "--out", str(bad_out)])
        self.assertEqual(rc, 2)
        self.assertIn("must be outside the repository/package tree", err)
        self.assertFalse(bad_out.exists())

    def test_cleanup_command_success_and_failure(self) -> None:
        with mock.patch.object(cli, "cleanup_stale_capture", return_value={"cleaned": True}) as fake:
            rc, out, err = self.run_cli(["cleanup"])
        self.assertEqual(rc, 0, err)
        fake.assert_called_once()
        with mock.patch.object(cli, "cleanup_stale_capture", side_effect=cli.CaptureError("hosts still mapped")):
            rc, out, err = self.run_cli(["cleanup"])
        self.assertEqual(rc, 1)
        self.assertIn("cleanup failed: hosts still mapped", err)


    def test_dry_run_json_plan_for_repeat_passes_is_bounded(self) -> None:
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--passes", "4", "--pass-interval", "1.5", "--json"])
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["passes_requested"], 4)
        self.assertEqual(plan["pass_interval_seconds"], 1.5)
        self.assertEqual(plan["max_requests"], 12)
        self.assertNotIn(TOKEN, out)
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--passes", "4", "--pass-interval", "1.5"])
        self.assertEqual(rc, 0, err)
        self.assertIn("passes     : 4 sequential", out)
        self.assertIn("at most 12 requests", out)

    def test_confirm_repeat_passes_stops_at_429_and_reports_aggregates(self) -> None:
        report = sample_report(ok=False)
        report["passes_requested"] = 3
        report["passes_completed"] = 1
        report["pass_interval_seconds"] = 2.5
        report["rate_limited"] = True
        report["cancelled"] = False
        report["activity_total"] = 9
        report["requests_sent"] = 4
        report["stopped_reason"] = "not_accepted"
        report["activities"] = [
            {**activity_result(activity_id), "pass_index": 1} for activity_id in client.KNOWN_ACTIVITIES
        ]
        limited = activity_result(client.KNOWN_ACTIVITIES[0])
        limited.update({"pass_index": 2, "status": 429, "accepted": False, "rewarded": False,
                        "rewards": [], "hash_status": None, "retry_after": "12"})
        report["activities"].append(limited)
        with mock.patch.object(cli, "redeem_passes", return_value=report) as fake:
            rc, out, err = self.run_cli([
                *self.base, "--passes", "3", "--pass-interval", "2.5", "--confirm-send",
            ])
        self.assertEqual(rc, 1, err)
        self.assertEqual(err, "")
        fake.assert_called_once()
        self.assertEqual(fake.call_args.kwargs["passes"], 3)
        self.assertEqual(fake.call_args.kwargs["pass_interval"], 2.5)
        self.assertIn("passes     : 1/3 completed", out)
        self.assertIn("requests   : 4/9 sent", out)
        self.assertIn("pass=2", out)
        self.assertIn("status=429", out)
        self.assertIn("retry_after: 12", out)
        self.assertIn("rate_limit : HTTP 429 observed", out)
        self.assertIn("Requested passes finished", out)
        self.assertNotIn(TOKEN, out)


if __name__ == "__main__":
    unittest.main()
