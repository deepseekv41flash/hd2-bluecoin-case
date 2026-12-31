from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import cli, client, token_store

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
        "activity_total": 1,
        "requests_sent": 1,
        "requests_succeeded": 1 if ok else 0,
        "activities": [{
            **activity_result(2140130854),
            "pass_index": 1,
            "attempt": 1,
            "status": 200 if ok else 401,
            "hash_status": "SignatureValid" if ok else None,
            "accepted": ok,
            "rewarded": ok,
            "rewards": [{"mixId": 2254107389, "amount": 10}] if ok else [],
        }],
        "stopped_reason": None if ok else "not_accepted",
        "passes_requested": 1,
        "passes_completed": 1 if ok else 0,
        "pass_interval_seconds": client.DEFAULT_PASS_INTERVAL_SECONDS,
        "reward_mix_id": client.DEFAULT_REWARD_MIX_ID,
        "rate_limited": False,
        "rate_limit_exhausted": False,
        "rate_limit_events": 0,
        "rate_limit_waits": 0,
        "rate_limit_cooldown_seconds": client.DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS,
        "max_rate_limit_retries": client.DEFAULT_MAX_RATE_LIMIT_RETRIES,
        "send_mode": "steady",
        "batch_size": None,
        "batch_cooldown_seconds": None,
        "cooldowns": [],
        "cancelled": False,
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
        self.assertNotIn("activityId32=170839374", out)
        self.assertNotIn("activityId32=1967761220", out)
        self.assertIn("selected mixId 2254107389", out)
        self.assertIn("one reward type per pass", out)
        self.assertIn("targets 1 rewarded requests across 1 pass(es)", out)
        self.assertIn("Only HTTP 429 may be waited on and retried (bounded)", out)
        self.assertIn("429 policy : wait 65s and retry pending pass, max 3 waits/run", out)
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
        self.assertEqual(plan["reward_mix_id"], client.DEFAULT_REWARD_MIX_ID)
        self.assertEqual(plan["activities"], [2140130854])
        self.assertEqual(plan["max_requests"], 1)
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
        self.assertEqual(kwargs["reward_mix_id"], client.DEFAULT_REWARD_MIX_ID)
        self.assertEqual(kwargs["send_mode"], "steady")
        self.assertEqual(kwargs["batch_size"], client.DEFAULT_BATCH_SIZE)
        self.assertEqual(kwargs["batch_cooldown"], client.DEFAULT_BATCH_COOLDOWN_SECONDS)
        self.assertEqual(kwargs["rate_limit_cooldown"], client.DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS)
        self.assertEqual(kwargs["max_rate_limit_retries"], client.DEFAULT_MAX_RATE_LIMIT_RETRIES)
        self.assertTrue(callable(kwargs["progress"]))
        self.assertNotIn("activities", kwargs)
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
        with mock.patch.object(cli, "redeem_passes", return_value=report) as fake:
            rc, out, err = self.run_cli([*self.base, "--confirm-send"])
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        fake.assert_called_once()
        self.assertIn("requests   : 1 HTTP attempt(s) (incl. 429); 0/1 targeted rewarded requests succeeded", out)
        self.assertIn("[1] attempt=1 activityId32=2140130854", out)
        self.assertIn("reward     : selected mixId 2254107389", out)
        self.assertIn("status=401", out)
        self.assertIn("stopped    : not_accepted", out)
        self.assertIn("result     : ok=False", out)
        self.assertIn("Run ended without completing the plan: not_accepted.", out)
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
            ([*self.base, "--passes", "201"], "passes must be"),
            ([*self.base, "--pass-interval", "-1"], "pass interval must be"),
            ([*self.base, "--pass-interval", "301"], "pass interval must be"),
            ([*self.base, "--send-mode", "burst", "--batch-size", "0"], "batch_size must be"),
            ([*self.base, "--send-mode", "burst", "--batch-size", "21"], "batch_size must be"),
            ([*self.base, "--send-mode", "burst", "--batch-size", "2", "--batch-cooldown", "-1"], "batch_cooldown must be"),
            ([*self.base, "--send-mode", "burst", "--batch-size", "2", "--batch-cooldown", "301"], "batch_cooldown must be"),
            ([*self.base, "--send-mode", "burst", "--batch-size", "2", "--batch-cooldown", "nan"], "batch_cooldown must be"),
            ([*self.base, "--rate-limit-cooldown", "-0.1"], "rate_limit_cooldown must be"),
            ([*self.base, "--rate-limit-cooldown", "301"], "rate_limit_cooldown must be"),
            ([*self.base, "--rate-limit-cooldown", "inf"], "rate_limit_cooldown must be"),
            ([*self.base, "--max-rate-limit-retries", "-1"], "max_rate_limit_retries must be"),
            ([*self.base, "--max-rate-limit-retries", "11"], "max_rate_limit_retries must be"),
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
        self.assertEqual(plan["reward_mix_id"], client.DEFAULT_REWARD_MIX_ID)
        self.assertEqual(plan["activities"], [2140130854])
        self.assertEqual(plan["max_requests"], 4)
        self.assertEqual(plan["send_mode"], "steady")
        self.assertIsNone(plan["batch_size"])
        self.assertIsNone(plan["batch_cooldown_seconds"])
        self.assertEqual(plan["max_http_attempts_without_429"], 7)
        self.assertNotIn(TOKEN, out)
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--passes", "4", "--pass-interval", "1.5"])
        self.assertEqual(rc, 0, err)
        self.assertIn("send mode  : steady; cooldown between rewarded passes: 1.5s", out)
        self.assertIn("targets 4 rewarded requests across 4 pass(es)", out)
        self.assertIn("429 policy : wait 65s and retry pending pass, max 3 waits/run", out)

    def test_confirm_repeat_passes_reports_exhausted_429_retry_aggregates(self) -> None:
        report = sample_report(ok=False)
        report.update({
            "passes_requested": 3, "passes_completed": 1, "pass_interval_seconds": 2.5,
            "rate_limited": True, "cancelled": False, "activity_total": 3,
            "requests_sent": 5, "requests_succeeded": 1, "stopped_reason": "rate_limited",
            "rate_limit_exhausted": True, "rate_limit_events": 4, "rate_limit_waits": 3,
            "max_rate_limit_retries": 3,
            "reward_mix_id": client.REQUISITION_MIX_ID,
        })
        first = {**activity_result(1967761220), "pass_index": 1, "attempt": 1,
                 "rewards": [{"mixId": 3608481516, "amount": 100}]}
        limited = []
        for attempt in range(1, 5):
            limited.append({**activity_result(1967761220), "pass_index": 2, "attempt": attempt,
                            "status": 429, "accepted": False, "rewarded": False, "rewards": [],
                            "hash_status": None, "retry_after": "12"})
        report["activities"] = [first, *limited]
        with mock.patch.object(cli, "redeem_passes", return_value=report) as fake:
            rc, out, err = self.run_cli([
                *self.base, "--mix-id", str(client.REQUISITION_MIX_ID),
                "--passes", "3", "--pass-interval", "2.5", "--confirm-send",
            ])
        self.assertEqual(rc, 1, err)
        self.assertEqual(err, "")
        fake.assert_called_once()
        self.assertEqual(fake.call_args.kwargs["passes"], 3)
        self.assertEqual(fake.call_args.kwargs["pass_interval"], 2.5)
        self.assertEqual(fake.call_args.kwargs["reward_mix_id"], client.REQUISITION_MIX_ID)
        self.assertIn("reward     : selected mixId 3608481516", out)
        self.assertIn("passes     : 1/3 completed", out)
        self.assertIn("requests   : 5 HTTP attempt(s) (incl. 429); 1/3 targeted rewarded requests succeeded", out)
        self.assertIn("pass=2", out)
        self.assertIn("pass=2 attempt=1", out)
        self.assertIn("pass=2 attempt=4", out)
        self.assertIn("status=429", out)
        self.assertIn("retry_after: 12", out)
        self.assertIn("rate_limit : HTTP 429 observed 4 time(s); completed bounded wait(s) 3; retry limit 3", out)
        self.assertIn("stopped    : rate_limited", out)
        self.assertIn("Run ended without completing the plan: rate_limited.", out)
        self.assertNotIn("Requested passes finished", out)
        self.assertNotIn(TOKEN, out)

    def test_burst_plan_and_confirmed_kwargs_show_progress(self) -> None:
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([
                *self.base, "--send-mode", "burst", "--batch-size", "2", "--batch-count", "3",
                "--batch-cooldown", "60", "--rate-limit-cooldown", "70",
                "--max-rate-limit-retries", "4", "--json",
            ])
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["send_mode"], "burst")
        self.assertEqual(plan["batch_size"], 2)
        self.assertEqual(plan["batch_count"], 3)
        self.assertEqual(plan["batch_cooldown_seconds"], 60.0)
        self.assertIsNone(plan["pass_interval_seconds"])
        self.assertEqual(plan["rate_limit_cooldown_seconds"], 70.0)
        self.assertEqual(plan["max_rate_limit_retries"], 4)
        self.assertEqual(plan["max_requests"], 6)
        self.assertEqual(plan["max_http_attempts_without_429"], 10)
        self.assertEqual(plan["activities"], [2140130854])
        self.assertNotIn(TOKEN, out)
        # Human dry-run explains cadence and retry bounds without sending.
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([
                *self.base, "--send-mode", "burst", "--batch-size", "2", "--batch-count", "3",
                "--batch-cooldown", "60", "--rate-limit-cooldown", "70", "--max-rate-limit-retries", "0",
            ])
        self.assertEqual(rc, 0, err)
        self.assertIn("send mode  : burst; batch_size=2, batch_count=3, batch_cooldown=60s (total rounds = batch_size × batch_count = 6; no intra-batch pause)", out)
        self.assertIn("429 policy : immediate stop (max 0 waits/run)", out)
        self.assertIn("targets 6 rewarded requests across 6 pass(es)", out)

        report = sample_report(ok=True)
        report.update({"passes_requested": 6, "passes_completed": 6, "activity_total": 6,
                       "requests_sent": 6, "requests_succeeded": 6, "send_mode": "burst",
                       "batch_size": 2, "batch_count": 3, "batch_cooldown_seconds": 60.0, "pass_interval_seconds": None,
                       "rate_limit_cooldown_seconds": 70.0, "max_rate_limit_retries": 4})
        events: list[dict] = []
        def fake_redeem_passes(**kwargs):
            progress = kwargs["progress"]
            progress({"event": "cooldown", "kind": "rate_limit", "pass_index": 2, "waited_seconds": 70.0})
            progress({"event": "cooldown", "kind": "batch", "completed_passes": 2, "next_pass_index": 3, "waited_seconds": 60.0})
            progress({"event": "resume", "kind": "batch", "next_pass_index": 3})
            events.append(kwargs)
            return report
        with mock.patch.object(cli, "redeem_passes", side_effect=fake_redeem_passes):
            rc, out, err = self.run_cli([
                *self.base, "--send-mode", "burst", "--batch-size", "2", "--batch-count", "3",
                "--batch-cooldown", "60", "--rate-limit-cooldown", "70",
                "--max-rate-limit-retries", "4", "--confirm-send",
            ])
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(events), 1)
        kwargs = events[0]
        self.assertEqual((kwargs["send_mode"], kwargs["batch_size"], kwargs["batch_cooldown"]), ("burst", 2, 60.0))
        self.assertEqual((kwargs["pass_interval"], kwargs["rate_limit_cooldown"], kwargs["max_rate_limit_retries"]), (client.DEFAULT_PASS_INTERVAL_SECONDS, 70.0, 4))
        self.assertEqual((kwargs["passes"], kwargs["reward_mix_id"]), (6, client.DEFAULT_REWARD_MIX_ID))
        self.assertIn("[429] pass 2: waiting 70s before bounded retry", out)
        self.assertIn("[burst] completed 2 pass(es): waiting 60s before pass 3", out)
        self.assertIn("[burst] resuming at pass 3", out)
        self.assertIn("send mode  : burst; batch_size=2, batch_count=3, batch_cooldown=60s", out)
        self.assertIn("Requested work finished and was rewarded.", out)
        self.assertNotIn(TOKEN, out)

    def test_cli_mode_specific_parameters_and_product_limit(self) -> None:
        # Help text is derived from the same limits as validation, including the description prose.
        help_out = io.StringIO()
        with contextlib.redirect_stdout(help_out), self.assertRaises(SystemExit) as exited:
            cli.main(["redeem", "--help"])
        self.assertEqual(exited.exception.code, 0)
        help_text = help_out.getvalue()
        for needle in ("up to 200 passes", "(1..200,", "(1..20,", "<= 200"):
            self.assertIn(needle, help_text)
        # Default burst: 8 per batch x 1 batch = 8 total; no pass/interval base input.
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--send-mode", "burst", "--json"])
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual((plan["batch_size"], plan["batch_count"], plan["passes_requested"]), (8, 1, 8))
        self.assertIsNone(plan["pass_interval_seconds"])
        self.assertEqual((plan["max_requests"], plan["max_http_attempts_without_429"]), (8, 11))
        # Maximum exact product 4 x 5 = 20 is accepted; larger products and counts fail before any send.
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--send-mode", "burst", "--batch-size", "4", "--batch-count", "5", "--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["passes_requested"], 20)
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--send-mode", "burst", "--batch-size", "10", "--batch-count", "20", "--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["passes_requested"], 200)
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--passes", "200", "--pass-interval", "0", "--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["passes_requested"], 200)
        bad = [
            (["--send-mode", "burst", "--batch-count", "0"], "batch_count must be"),
            (["--send-mode", "burst", "--batch-count", "201"], "batch_count must be"),
            (["--send-mode", "burst", "--batch-size", "3", "--batch-count", "71"], "must not exceed 200"),
            (["--send-mode", "burst", "--batch-size", "19", "--batch-count", "11"], "must not exceed 200"),
            (["--send-mode", "burst", "--passes", "5"], "--passes is steady-only"),
            (["--send-mode", "burst", "--pass-interval", "7"], "--pass-interval is steady-only"),
            (["--send-mode", "steady", "--batch-size", "2"], "--batch-size is burst-only"),
            (["--send-mode", "steady", "--batch-count", "2"], "--batch-count is burst-only"),
            (["--send-mode", "steady", "--batch-cooldown", "60"], "--batch-cooldown is burst-only"),
        ]
        for extra, needle in bad:
            with self.subTest(extra=extra):
                with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")):
                    rc, out, err = self.run_cli([*self.base, *extra, "--json"])
                self.assertEqual(rc, 2)
                self.assertIn(needle, err)
                self.assertEqual(out, "")
                self.assertNotIn(TOKEN, err)
        # Burst with batch size 9 is allowed but warns about the observed failure boundary.
        report = sample_report(ok=True)
        report.update({"send_mode": "burst", "batch_size": 9, "batch_count": 1, "batch_cooldown_seconds": 65.0,
                       "passes_requested": 9, "passes_completed": 9, "activity_total": 9})
        with mock.patch.object(cli, "redeem_passes", return_value=report):
            rc, out, err = self.run_cli([*self.base, "--send-mode", "burst", "--batch-size", "9", "--confirm-send"])
        self.assertEqual(rc, 0, err)
        self.assertIn("batch size 9 reaches the observed 9-success failure boundary", out)
        self.assertIn("9 passes per batch x 1 batches = 9 total passes", out)
        self.assertIn("batch_size=9, batch_count=1, batch_cooldown=65s", out)

    def test_burst_zero_retry_cli_displays_immediate_policy(self) -> None:
        report = sample_report(ok=True)
        report.update({"send_mode": "burst", "batch_size": 8, "batch_count": 1, "batch_cooldown_seconds": 65.0,
                       "max_rate_limit_retries": 0, "requests_succeeded": 1})
        with mock.patch.object(cli, "redeem_passes", return_value=report) as fake:
            rc, out, err = self.run_cli([*self.base, "--send-mode", "burst", "--max-rate-limit-retries", "0", "--confirm-send"])
        self.assertEqual(rc, 0, err)
        self.assertIn("HTTP 429 stops immediately (max 0 waits/run)", out)
        self.assertIn("send mode  : burst; batch_size=8, batch_count=1, batch_cooldown=65s", out)
        self.assertEqual(fake.call_args.kwargs["max_rate_limit_retries"], 0)
        self.assertEqual(fake.call_args.kwargs["passes"], 8)
        self.assertEqual(fake.call_args.kwargs["batch_size"], 8)
        self.assertEqual(fake.call_args.kwargs["pass_interval"], client.DEFAULT_PASS_INTERVAL_SECONDS)

    def test_saved_token_is_loaded_probed_before_reward_send_and_never_printed(self) -> None:
        report = sample_report(ok=True)
        order: list[str] = []
        probe_result = {"state": "valid", "status": 200, "hash_status": "SignatureValid",
                        "elapsed_seconds": 0.1, "network_error": None, "retry_after": None,
                        "path": client.TOKEN_PROBE_PATH, "token_sha8": client.token_sha8(TOKEN)}
        def fake_load():
            order.append("load"); return TOKEN
        def fake_probe(**kwargs):
            order.append("probe"); return probe_result
        def fake_redeem(**kwargs):
            order.append("redeem"); return report
        with mock.patch.object(cli.token_store, "load_token", side_effect=fake_load) as load, \
             mock.patch.object(cli, "probe_token", side_effect=fake_probe) as probe, \
             mock.patch.object(cli, "redeem_passes", side_effect=fake_redeem) as redeem:
            rc, out, err = self.run_cli(["redeem", "--saved-token", "--keyblock-file", str(self.block_file), "--confirm-send"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(err, "")
        self.assertEqual(order, ["load", "probe", "redeem"])
        load.assert_called_once_with()
        probe.assert_called_once()
        self.assertEqual((probe.call_args.kwargs["token"], probe.call_args.kwargs["keyblock"]), (TOKEN, BLOCK))
        self.assertEqual((probe.call_args.kwargs["ua"], probe.call_args.kwargs["key_id"]), (client.LEGACY_UA, client.LEGACY_KEY_ID))
        self.assertEqual(redeem.call_args.kwargs["token"], TOKEN)
        self.assertEqual(redeem.call_args.kwargs["keyblock"], BLOCK)
        self.assertIn("saved token liveness: valid (HTTP 200, sha8=" + client.token_sha8(TOKEN) + ")", out)
        self.assertNotIn(TOKEN, out + err)

    def test_saved_token_dry_run_only_probes_and_reports_that_fact(self) -> None:
        probe_result = {"state": "valid", "status": 200, "hash_status": "SignatureValid",
                        "elapsed_seconds": 0.1, "network_error": None, "retry_after": None,
                        "path": client.TOKEN_PROBE_PATH, "token_sha8": client.token_sha8(TOKEN)}
        with mock.patch.object(cli.token_store, "load_token", return_value=TOKEN), \
             mock.patch.object(cli, "probe_token", return_value=probe_result) as probe, \
             mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send rewards")):
            rc, out, err = self.run_cli(["redeem", "--saved-token", "--keyblock-file", str(self.block_file), "--json"])
        self.assertEqual(rc, 0, err)
        probe.assert_called_once()
        plan = json.loads(out)
        self.assertEqual(plan["mode"], "dry-run")
        self.assertEqual(plan["saved_token_probe"]["state"], "valid")
        self.assertEqual(plan["saved_token_probe"]["status"], 200)
        self.assertNotIn(TOKEN, out)
        with mock.patch.object(cli.token_store, "load_token", return_value=TOKEN), \
             mock.patch.object(cli, "probe_token", return_value=probe_result), \
             mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send rewards")):
            rc, out, err = self.run_cli(["redeem", "--saved-token", "--keyblock-file", str(self.block_file)])
        self.assertEqual(rc, 0, err)
        self.assertIn("mode       : DRY-RUN (liveness probe only; no reward request sent)", out)
        self.assertIn("DRY-RUN: nothing was sent.", out)
        self.assertNotIn(TOKEN, out)

    def test_saved_token_invalid_or_unknown_blocks_all_reward_sends(self) -> None:
        cases = [("invalid", 401, 1, "superseded by a new login"), ("invalid", 403, 1, "capture again"),
                 ("unknown", 429, 2, "could not be confirmed"), ("unknown", None, 2, "could not be confirmed")]
        for state, status, expected_rc, needle in cases:
            with self.subTest(state=state, status=status):
                probe_result = {"state": state, "status": status, "hash_status": None, "elapsed_seconds": 0.1,
                                "network_error": None, "retry_after": None, "path": client.TOKEN_PROBE_PATH,
                                "token_sha8": client.token_sha8(TOKEN)}
                with mock.patch.object(cli.token_store, "load_token", return_value=TOKEN), \
                     mock.patch.object(cli, "probe_token", return_value=probe_result) as probe, \
                     mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send rewards")) as redeem:
                    rc, out, err = self.run_cli(["redeem", "--saved-token", "--keyblock-file", str(self.block_file), "--confirm-send"])
                self.assertEqual(rc, expected_rc)
                probe.assert_called_once()
                redeem.assert_not_called()
                self.assertIn(needle, err)
                self.assertIn("status=", err)
                self.assertEqual(out, "")
                self.assertNotIn(TOKEN, out + err)

    def test_saved_token_read_or_invalid_policy_error_never_probes_or_sends(self) -> None:
        with mock.patch.object(cli.token_store, "load_token", side_effect=token_store.TokenStoreError("saved session token is unreadable")), \
             mock.patch.object(cli, "probe_token", side_effect=AssertionError("must not probe")), \
             mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")):
            rc, out, err = self.run_cli(["redeem", "--saved-token", "--keyblock-file", str(self.block_file), "--confirm-send"])
        self.assertEqual(rc, 2)
        self.assertIn("saved session token is unreadable", err)
        with mock.patch.object(cli.token_store, "load_token", return_value=TOKEN), \
             mock.patch.object(cli, "probe_token", side_effect=AssertionError("must not probe invalid policy")), \
             mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("must not send")):
            rc, out, err = self.run_cli(["redeem", "--saved-token", "--keyblock-file", str(self.block_file),
                                          "--send-mode", "burst", "--batch-size", "0", "--confirm-send"])
        self.assertEqual(rc, 2)
        self.assertIn("batch_size must be", err)
        self.assertNotIn(TOKEN, out + err)

    def test_token_cli_save_status_probe_delete_and_errors(self) -> None:
        meta = {"exists": True, "readable": True, "saved_utc": "2026-12-30T00:00:00+00:00",
                "token_sha8": client.token_sha8(TOKEN), "protection": token_store.VAULT_PROTECTION}
        with mock.patch.object(cli.token_store, "save_token") as save, \
             mock.patch.object(cli.token_store, "vault_metadata", return_value=meta):
            rc, out, err = self.run_cli(["token", "save", "--token-file", str(self.token_file)])
        self.assertEqual(rc, 0, err)
        save.assert_called_once_with(TOKEN)
        self.assertIn("Windows DPAPI (current user)", out)
        self.assertIn("source was not removed", out)
        self.assertNotIn(TOKEN, out + err)
        with mock.patch.object(cli.token_store, "save_token", side_effect=AssertionError("must not save")):
            rc, out, err = self.run_cli(["token", "save"])
        self.assertEqual(rc, 2)
        self.assertIn("--token-file", err)
        bad = self.tmp / "bad.txt"; bad.write_text("not a UUID", encoding="ascii")
        with mock.patch.object(cli.token_store, "save_token", side_effect=AssertionError("must not save")):
            rc, out, err = self.run_cli(["token", "save", "--token-file", str(bad)])
        self.assertEqual(rc, 2)
        self.assertIn("token file must contain", err)
        with mock.patch.object(cli.token_store, "vault_metadata", return_value=meta):
            rc, out, err = self.run_cli(["token", "status", "--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out), meta)
        with mock.patch.object(cli.token_store, "delete_token", return_value=True):
            rc, out, err = self.run_cli(["token", "delete"])
        self.assertEqual(rc, 0, err); self.assertIn("saved token removed.", out)
        with mock.patch.object(cli.token_store, "delete_token", return_value=False):
            rc, out, err = self.run_cli(["token", "delete"])
        self.assertEqual(rc, 0, err); self.assertIn("no saved token was present.", out)
        with mock.patch.object(cli.token_store, "vault_metadata", return_value={"exists": False}):
            rc, out, err = self.run_cli(["token", "status"])
        self.assertEqual(rc, 0, err); self.assertIn("no saved token.", out)
        with mock.patch.object(cli.token_store, "vault_metadata", return_value={"exists": True, "readable": False}):
            rc, out, err = self.run_cli(["token", "status"])
        self.assertEqual(rc, 0, err); self.assertIn("unreadable/unrecognized", out)

    def test_token_probe_cli_exit_codes_json_and_no_secret_display(self) -> None:
        base_result = {"state": "valid", "status": 200, "hash_status": "SignatureValid",
                       "elapsed_seconds": 0.2, "network_error": None, "retry_after": None,
                       "path": client.TOKEN_PROBE_PATH, "token_sha8": client.token_sha8(TOKEN)}
        cases = [("valid", 200, 0, "saved token probe: valid", None),
                 ("invalid", 401, 1, "no longer valid", None),
                 ("unknown", 429, 2, "Liveness is unknown", "not proof the token is invalid")]
        for state, status, expected_rc, first, second in cases:
            with self.subTest(state=state):
                result = {**base_result, "state": state, "status": status}
                with mock.patch.object(cli.token_store, "load_token", return_value=TOKEN), \
                     mock.patch.object(cli, "probe_token", return_value=result) as probe:
                    rc, out, err = self.run_cli(["token", "probe", "--keyblock-file", str(self.block_file)])
                self.assertEqual(rc, expected_rc, err)
                self.assertEqual(probe.call_args.kwargs["token"], TOKEN)
                self.assertEqual(probe.call_args.kwargs["keyblock"], BLOCK)
                self.assertEqual(probe.call_args.kwargs["timeout"], 20.0)
                self.assertIn(first, out)
                if second: self.assertIn(second, out)
                self.assertNotIn(TOKEN, out + err)
        with mock.patch.object(cli.token_store, "load_token", return_value=TOKEN), \
             mock.patch.object(cli, "probe_token", return_value=base_result):
            rc, out, err = self.run_cli(["token", "probe", "--keyblock-file", str(self.block_file), "--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out), base_result)
        self.assertNotIn(TOKEN, out)
        with mock.patch.object(cli.token_store, "load_token", side_effect=token_store.TokenStoreError("no saved session token")):
            rc, out, err = self.run_cli(["token", "probe", "--keyblock-file", str(self.block_file)])
        self.assertEqual(rc, 2); self.assertIn("no saved session token", err)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI vault is Windows-only")
    def test_token_cli_real_vault_roundtrip_and_probe(self) -> None:
        vault = self.tmp / "private-vault" / "session_vault.dat"
        with mock.patch.dict(os.environ, {token_store.VAULT_ENV_OVERRIDE: str(vault)}):
            rc, out, err = self.run_cli(["token", "save", "--token-file", str(self.token_file)])
            self.assertEqual(rc, 0, err)
            self.assertTrue(vault.is_file())
            self.assertNotIn(TOKEN, out + err)
            self.assertEqual(token_store.load_token(), TOKEN)
            rc, out, err = self.run_cli(["token", "status", "--json"])
            self.assertEqual(rc, 0, err)
            parsed = json.loads(out)
            self.assertTrue(parsed["exists"]); self.assertTrue(parsed["readable"])
            self.assertEqual(parsed["token_sha8"], client.token_sha8(TOKEN))
            probe_result = {"state": "valid", "status": 200, "hash_status": None, "elapsed_seconds": 0.1,
                            "network_error": None, "retry_after": None, "path": client.TOKEN_PROBE_PATH,
                            "token_sha8": client.token_sha8(TOKEN)}
            with mock.patch.object(cli, "probe_token", return_value=probe_result) as probe:
                rc, out, err = self.run_cli(["token", "probe", "--keyblock-file", str(self.block_file), "--json"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(probe.call_args.kwargs["token"], TOKEN)
            self.assertNotIn(TOKEN, out + err)
            rc, out, err = self.run_cli(["token", "delete"])
            self.assertEqual(rc, 0, err); self.assertIn("saved token removed.", out)
            self.assertFalse(vault.exists())
            rc, out, err = self.run_cli(["token", "probe", "--keyblock-file", str(self.block_file)])
            self.assertEqual(rc, 2); self.assertIn("no saved session token", err)

    def test_capture_save_token_opt_in_and_failure_reporting(self) -> None:
        out_file = self.tmp / "captured-vault-optin" / "token.txt"
        with mock.patch.object(cli, "capture_token", return_value=TOKEN), \
             mock.patch.object(cli.token_store, "save_token") as save, \
             mock.patch.object(cli.token_store, "vault_metadata", return_value={"token_sha8": client.token_sha8(TOKEN)}):
            rc, out, err = self.run_cli(["capture", "--out", str(out_file), "--save-token"])
        self.assertEqual(rc, 0, err)
        save.assert_called_once_with(TOKEN)
        self.assertEqual(out_file.read_text(encoding="ascii"), TOKEN + "\n")
        self.assertIn("token also saved in the per-user DPAPI-encrypted vault", out)
        self.assertNotIn(TOKEN, out + err)
        out_file2 = self.tmp / "captured-vault-fail" / "token.txt"
        with mock.patch.object(cli, "capture_token", return_value=TOKEN), \
             mock.patch.object(cli.token_store, "save_token", side_effect=token_store.TokenStoreError("could not write the encrypted token vault")):
            rc, out, err = self.run_cli(["capture", "--out", str(out_file2), "--save-token"])
        self.assertEqual(rc, 1)
        self.assertIn("capture succeeded but encrypted vault save failed", err)
        self.assertEqual(out_file2.read_text(encoding="ascii"), TOKEN + "\n")
        self.assertNotIn(TOKEN, out + err)
        out_file3 = self.tmp / "captured-default" / "token.txt"
        with mock.patch.object(cli, "capture_token", return_value=TOKEN), \
             mock.patch.object(cli.token_store, "save_token", side_effect=AssertionError("opt-in only")):
            rc, out, err = self.run_cli(["capture", "--out", str(out_file3)])
        self.assertEqual(rc, 0, err)
        self.assertNotIn("also saved in the per-user DPAPI", out)

    def test_every_selectable_mix_id_plans_only_its_own_activity(self) -> None:
        expected = {
            2254107389: 2140130854,
            1276729503: 170839374,
            3608481516: 1967761220,
        }
        self.assertEqual(client.SELECTABLE_REWARD_MIX_IDS, tuple(expected))
        for mix_id, activity_id in expected.items():
            with self.subTest(mix_id=mix_id):
                with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
                    rc, out, err = self.run_cli([*self.base, "--mix-id", str(mix_id), "--passes", "3", "--json"])
                self.assertEqual(rc, 0, err)
                plan = json.loads(out)
                self.assertEqual(plan["reward_mix_id"], mix_id)
                self.assertEqual(plan["activities"], [activity_id])
                self.assertEqual(plan["max_requests"], 3)
                self.assertNotIn(TOKEN, out)

    def test_reward_mix_alias_flag_accepts_only_canonical_choices(self) -> None:
        with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")):
            rc, out, err = self.run_cli([*self.base, "--reward-mix-id", "1276729503", "--json"])
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["reward_mix_id"], 1276729503)
        self.assertEqual(plan["activities"], [170839374])
        self.assertEqual(plan["max_requests"], 1)
        for invalid in ("2398121714", "12345"):
            with self.subTest(invalid=invalid):
                err_out = io.StringIO()
                with mock.patch.object(cli, "redeem_passes", side_effect=AssertionError("network attempted")), \
                     contextlib.redirect_stderr(err_out), contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        cli.main([*self.base, "--mix-id", invalid, "--confirm-send"])
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn("invalid choice", err_out.getvalue())


if __name__ == "__main__":
    unittest.main()
