from __future__ import annotations

import contextlib
import gc
import json
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import client, gui, gui_model as gm
from hd2bluecoin.capture import CaptureError, CaptureEvent, CaptureResult

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/gui-flow"))
BLOCK = bytes((index * 13 + 5) & 255 for index in range(512))


def sample_report(mix_id: int = client.DEFAULT_REWARD_MIX_ID) -> dict:
    activity_id = client.activity_for_reward_mix(mix_id)
    if mix_id == client.SUPER_CREDITS_MIX_ID:
        rewards = [{"mixId": 2254107389, "amount": 10}]
    elif mix_id in (client.MEDALS_AVAILABLE_MIX_ID, client.MEDALS_TOTAL_MIX_ID):
        rewards = [{"mixId": 1276729503, "amount": 2}, {"mixId": 2398121714, "amount": 2}]
    else:
        rewards = [{"mixId": 3608481516, "amount": 100}]
    return {
        "ok": True, "host": "api.live.prod.thehelldiversgame.com",
        "path": "/api/Operation/Mission/ActivityV2", "method": "POST",
        "token_masked": "<session UUID, 36 chars, sha8=deadbeef>",
        "key_id": "t8w6", "ua_sha256": "ua-hash", "keyblock_bytes": 512,
        "activity_total": 1, "requests_sent": 1, "requests_succeeded": 1, "stopped_reason": None,
        "passes_requested": 1, "passes_completed": 1,
        "pass_interval_seconds": client.DEFAULT_PASS_INTERVAL_SECONDS,
        "reward_mix_id": mix_id, "rate_limited": False, "rate_limit_exhausted": False,
        "rate_limit_events": 0, "rate_limit_waits": 0,
        "rate_limit_cooldown_seconds": client.DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS,
        "max_rate_limit_retries": client.DEFAULT_MAX_RATE_LIMIT_RETRIES,
        "send_mode": "steady", "batch_size": None, "batch_cooldown_seconds": None,
        "cooldowns": [], "cancelled": False,
        "activities": [{
            "activity_id": activity_id, "pass_index": 1, "attempt": 1,
            "status": 200, "hash_status": "SignatureValid",
            "accepted": True, "rewarded": True, "rewards": rewards,
            "ct": 1700000000000000, "x_signature": "sig-secret",
            "request_payload": {"uniqueId": 99}, "request_body_sha256": "r" * 64,
            "response_bytes": 99, "response_sha256": "s" * 64,
            "elapsed_seconds": 0.1, "network_error": None,
        }],
    }


def sample_repeat_report(mix_id: int = client.REQUISITION_MIX_ID) -> dict:
    report = sample_report(mix_id)
    first = report["activities"][0]
    limited = [{
        **first, "pass_index": 2, "attempt": attempt, "status": 429,
        "accepted": False, "rewarded": False, "rewards": [],
        "hash_status": None, "retry_after": "12",
    } for attempt in range(1, 5)]
    report.update({
        "ok": False, "activity_total": 2, "requests_sent": 5, "requests_succeeded": 1,
        "stopped_reason": "rate_limited", "passes_requested": 2,
        "passes_completed": 1, "pass_interval_seconds": 1.5,
        "rate_limited": True, "rate_limit_exhausted": True, "cancelled": False,
        "rate_limit_events": 4, "rate_limit_waits": 3, "max_rate_limit_retries": 3,
        "cooldowns": [{"kind": "rate_limit", "pass_index": 2, "attempt": n, "waited": True} for n in range(1, 4)],
        "activities": [first, *limited],
    })
    return report


class FakeBackend:
    def __init__(self) -> None:
        self.capture_calls: list[dict] = []
        self.redeem_calls: list[dict] = []
        self.preview_calls: list[str | None] = []
        self.block_until_cancel = False
        self.cancel_mode = False
        self.cleanup_results: list[object] = []
        self.report = sample_report()
        self.redeem_error: BaseException | None = None

    def capture_session(self, **kwargs):
        self.capture_calls.append(kwargs)
        progress = kwargs.get("progress")
        log = kwargs.get("log")
        cancel_event = kwargs.get("cancel_event")
        if log:
            log("[capture] synthetic log with local address 192.168.1.5")
        for phase in ("preparing", "resolving", "certificates", "starting", "arming", "armed", "waiting"):
            if progress:
                data = {"timeout": 180.0} if phase == "armed" else {}
                progress(CaptureEvent(phase, phase + " synthetic", data))
        if self.block_until_cancel:
            cancel_event.wait(5.0)
            if self.cancel_mode:
                raise CaptureError(
                    "capture was cancelled before a token was observed; hosts and local trust were cleaned up.",
                    code="cancelled", phase="waiting", hosts_clean=True, cert_removed=True,
                    cleanup_complete=True,
                )
        if progress:
            progress(CaptureEvent("captured", "captured synthetic"))
            progress(CaptureEvent("cleanup", "cleanup synthetic"))
        if log:
            log("[capture] cleanup complete synthetic")
        return CaptureResult(token=TOKEN, hosts_clean=True, cert_removed=True, elapsed_seconds=0.2)

    def cleanup(self, **kwargs):
        item = self.cleanup_results.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    def load_signing_material(self, exe_path=None):
        self.preview_calls.append(exe_path)
        return BLOCK, Path("helldivers2.exe")

    def redeem_passes(self, **kwargs):
        self.redeem_calls.append(kwargs)
        if self.redeem_error is not None:
            raise self.redeem_error
        return self.report


def widget_texts(widget) -> list[str]:
    texts: list[str] = []
    for child in widget.winfo_children():
        try:
            text = child.cget("text")
        except Exception:
            text = ""
        if text:
            texts.append(str(text))
        texts.extend(widget_texts(child))
    return texts


class GuiFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            import tkinter as tk
        except ImportError as exc:  # pragma: no cover
            self.skipTest(f"tkinter unavailable: {exc}")
        try:
            root = tk.Tk()
        except tk.TclError as exc:  # pragma: no cover - depends on CI display availability
            self.skipTest(f"Tk display not available: {exc}")
        root.withdraw()
        self.root = root
        self.addCleanup(self._dispose_root)
        self.backend = FakeBackend()
        self._stack = contextlib.ExitStack()
        self.addCleanup(self._stack.close)
        self._stack.enter_context(mock.patch.object(gui, "capture_session", side_effect=self.backend.capture_session))
        self._stack.enter_context(mock.patch.object(gui, "cleanup_stale_capture", side_effect=self.backend.cleanup))
        self._stack.enter_context(mock.patch.object(gui.gm, "load_signing_material", side_effect=self.backend.load_signing_material))
        self._stack.enter_context(mock.patch.object(gui.gm, "inspect_system_status", return_value=gm.ready_status()))
        self._stack.enter_context(mock.patch.object(gui.gm, "inspect_system_status", return_value=gm.ready_status()))
        self._stack.enter_context(mock.patch.object(gui, "redeem_passes", side_effect=self.backend.redeem_passes))
        self.app = gui.BlueCoinApp(self.root)

    def _dispose_root(self) -> None:
        # Let any daemon worker exit before tearing down the Tk interpreter.
        # If a worker still holds the BlueCoinApp frame, releasing the last Tk
        # reference in that thread can abort the process with Tcl_AsyncDelete.
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            workers = [t for t in threading.enumerate() if t.name.startswith("hd2bc-") and t.is_alive()]
            if not workers:
                break
            try:
                self.root.update()
            except Exception:
                pass
            time.sleep(0.01)
        app = getattr(self, "app", None)
        if app is not None and not app._destroying:
            try:
                app._destroy_window()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass
        self.app = None
        self.root = None
        # Collect Tk circular references in the main thread, not in a worker.
        gc.collect()

    def _pump(self, predicate, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            try:
                self.root.update()
            except Exception as exc:
                if predicate():
                    return
                self.fail(f"Tk update failed while pumping: {exc}")
            time.sleep(0.01)
        self.fail(f"condition not met: phase={self.app.phase} busy={self.app.busy}")

    def test_happy_path_capture_preview_confirm_send_result(self) -> None:
        app = self.app
        self.assertEqual(app.phase, "start")
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        self.assertEqual(app.token, TOKEN)
        self.assertEqual(app.keyblock, BLOCK)
        self.assertEqual(app.system_status.level, "ready")
        self.assertIn("预演已就绪", app.status_title.cget("text"))
        close_hint = "token已获取，现在可以关闭游戏，但是重新登录需要重新获取token"
        self.assertEqual(gui.TOKEN_CAPTURED_CLOSE_HINT, close_hint)
        self.assertTrue(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")
        self.assertEqual(app.token_close_hint.cget("text"), close_hint)
        self.assertEqual(len(self.backend.capture_calls), 1)
        cap = self.backend.capture_calls[0]
        self.assertEqual(cap["timeout"], 180.0)
        self.assertFalse(cap["launch_game"])
        self.assertIsNotNone(cap["cancel_event"])
        self.assertEqual(self.backend.preview_calls, [None])
        self.assertNotIn(TOKEN, "\n".join(app.diag_lines))
        self.assertNotIn(TOKEN, app.status_detail.cget("text"))

        with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask:
            app._confirm_and_send()
        ask.assert_called_once()
        self.assertEqual(ask.call_args.kwargs.get("default"), "no")
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        call = self.backend.redeem_calls[0]
        self.assertEqual(call["token"], TOKEN)
        self.assertEqual(call["keyblock"], BLOCK)
        self.assertEqual(call["passes"], 1)
        self.assertEqual(call["pass_interval"], gui.DEFAULT_PASS_INTERVAL_SECONDS)
        self.assertEqual(call["reward_mix_id"], client.DEFAULT_REWARD_MIX_ID)
        self.assertEqual(call["send_mode"], "steady")
        self.assertIsNone(call["batch_size"])
        self.assertEqual(call["batch_cooldown"], client.DEFAULT_BATCH_COOLDOWN_SECONDS)
        self.assertEqual(call["rate_limit_cooldown"], client.DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS)
        self.assertEqual(call["max_rate_limit_retries"], client.DEFAULT_MAX_RATE_LIMIT_RETRIES)
        self.assertNotIn("activities", call)
        self.assertIsInstance(call["cancel_event"], threading.Event)
        self.assertEqual(app.report["requests_sent"], 1)
        self.assertEqual(app.reward_choice_var.get(), gui.DEFAULT_REWARD_LABEL)
        self.assertIn("已完成", app.status_title.cget("text"))
        self.assertTrue(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")

        snapshot = app._diagnostics_snapshot()
        text = json.dumps(snapshot, ensure_ascii=False)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("sig-secret", text)
        self.assertNotIn("uniqueId", text)
        self.assertNotIn("192.168.1.5", text)
        self.assertEqual(snapshot["report"]["reward_mix_id"], client.DEFAULT_REWARD_MIX_ID)
        self.assertEqual(snapshot["report"]["activities"][0]["rewards"], [{"mixId": 2254107389, "amount": 10}])
        self.assertEqual(snapshot["capture"]["outcome"]["token_sha8"], app.token_sha8)

        app._reset_to_start()
        self.assertEqual(app.phase, "start")
        self.assertIsNone(app.token)
        self.assertIsNone(app.keyblock)
        self.assertIsNone(app.report)
        self.assertEqual(app.reward_choice_var.get(), gui.DEFAULT_REWARD_LABEL)
        self.assertFalse(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "")

    def test_token_close_hint_appears_at_capture_and_survives_recovery_phase(self) -> None:
        app = self.app
        self.assertFalse(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "")
        app.phase = "capturing"
        app._on_capture_event(CaptureEvent("captured", "captured synthetic"))
        expected = "token已获取，现在可以关闭游戏，但是重新登录需要重新获取token"
        self.assertTrue(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")
        self.assertEqual(app.token_close_hint.cget("text"), expected)
        self.assertEqual(app.phase, "capturing")
        app._on_capture_event(CaptureEvent("cleanup", "cleanup synthetic"))
        self.assertTrue(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")
        self.assertEqual(app.token_close_hint.cget("text"), expected)
        self.assertIn("正在恢复系统", app.status_title.cget("text"))
        self.assertEqual(app.token_close_hint.cget("text"), expected)

    def test_token_close_hint_hidden_if_capture_fails_after_token_event(self) -> None:
        app = self.app
        app.phase = "capturing"
        app._on_capture_event(CaptureEvent("captured", "captured synthetic"))
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")
        app._handle_capture_error(CaptureError(
            "cleanup failed after token was observed", code="hosts_cleanup_failed",
            phase="cleanup", hosts_clean=False, cert_removed=False, cleanup_complete=False,
        ))
        self.assertIsNone(app.token)
        self.assertFalse(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "")

    def test_cancel_while_armed_returns_to_start_with_system_restored(self) -> None:
        self.backend.block_until_cancel = True
        self.backend.cancel_mode = True
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "armed")
        self.assertIn("已就绪", app.status_title.cget("text"))
        self.assertIn("等待剩余", app._body_refs["countdown"].cget("text"))
        app._cancel_capture()
        self._pump(lambda: app.phase == "start" and not app.busy)
        self.assertIsNone(app.token)
        self.assertFalse(app.system_unclean)
        self.assertIn("已取消抓取", app.info_message or "")
        self.assertIn("已取消抓取", app.status_detail.cget("text"))
        self.assertEqual(len(self.backend.redeem_calls), 0)

    def test_close_while_armed_cancels_then_destroys_after_cleanup(self) -> None:
        self.backend.block_until_cancel = True
        self.backend.cancel_mode = True
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "armed")
        app._on_close()
        self.assertTrue(app.close_requested)
        self._pump(lambda: app._destroying)
        self.assertIsNone(app.token)

    def test_cleanup_failure_then_retry_success(self) -> None:
        app = self.app
        app.system_status = gm.SystemStatus("needs_cleanup", "检测到上次抓取的遗留状态", "请清理", False, True, True)
        app.system_unclean = True
        app._render()
        self.assertIn("清理残留", [w.cget("text") for w in app.body.winfo_children()[0].winfo_children() if w.winfo_class() == "TButton"])
        failure = CaptureError(
            "hosts cleanup failed; relay left running", code="hosts_cleanup_failed", phase="cleanup",
            hosts_clean=False, cert_removed=False, cleanup_complete=False,
        )
        self.backend.cleanup_results = [failure, {"cleaned": True, "hosts_clean": True}]
        app._start_cleanup()
        self._pump(lambda: app.phase == "cleanup_error" and not app.busy)
        self.assertIn("hosts 恢复未完成", app.status_title.cget("text"))
        self.assertTrue(app.system_unclean)
        self.assertIsNone(app.token)
        app._start_cleanup()
        self._pump(lambda: app.phase == "start" and not app.busy)
        self.assertFalse(app.system_unclean)
        self.assertIn("清理完成", app.info_message or "")
        self.assertIsNone(app.cleanup_error)

    def test_cleanup_button_confirms_discard_of_in_memory_session(self) -> None:
        app = self.app
        app.token = TOKEN
        app.phase = "preview"
        self.backend.cleanup_results = [{"cleaned": True, "hosts_clean": True}]
        with mock.patch.object(gui.messagebox, "askyesno", return_value=False) as ask:
            app._on_cleanup_button()
        ask.assert_called_once()
        self.assertEqual(app.phase, "preview")
        self.assertEqual(app.token, TOKEN)
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            app._on_cleanup_button()
        self._pump(lambda: app.phase == "start" and not app.busy)
        self.assertIsNone(app.token)
        self.assertFalse(app.system_unclean)

    def test_repeat_passes_confirm_uses_same_session_and_stops_on_429(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        self.backend.report = sample_repeat_report()
        app.reward_choice_var.set(gui.REWARD_LABELS[client.REQUISITION_MIX_ID])
        app.passes_var.set("2")
        app.pass_interval_var.set("1.5")
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask:
            app._confirm_and_send()
        ask.assert_called_once()
        self.assertEqual(ask.call_args.kwargs.get("default"), "no")
        message = ask.call_args.kwargs.get("message", "")
        self.assertIn("2 轮", message)
        self.assertIn("3608481516", message)
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        call = self.backend.redeem_calls[0]
        self.assertEqual(call["token"], TOKEN)
        self.assertEqual(call["passes"], 2)
        self.assertEqual(call["pass_interval"], 1.5)
        self.assertEqual(call["reward_mix_id"], client.REQUISITION_MIX_ID)
        self.assertNotIn("activities", call)
        self.assertIn("429", app.status_title.cget("text"))
        self.assertIn("次数已用尽", app.status_title.cget("text"))
        tree = app._body_refs["result_tree"]
        values = [tree.item(item_id, "values") for item_id in tree.get_children()]
        self.assertEqual(len(values), 5)
        self.assertEqual(values[0][0], "1")
        self.assertIn("3608481516 × 100", values[0][6])
        for row in values[1:]:
            self.assertEqual(row[0], "2")
            self.assertEqual(row[3], "429")
            self.assertEqual(row[5], "未接受")
        self.assertIn("429自动等待重试次数已用尽", app.status_title.cget("text"))
        self.assertIn("实际HTTP尝试 5 条（含429），其中成功 1 条；等待 3 次后仍限流", app.status_detail.cget("text"))
        summary = gm.describe_stopped_reason(app.report or {})
        self.assertIn("HTTP 429", summary)
        self.assertIn("完成自动等待重试 3 次", summary)
        self.assertNotIn("没有重试", summary)
        snapshot = app._diagnostics_snapshot()
        dumped = json.dumps(snapshot, ensure_ascii=False)
        self.assertNotIn(TOKEN, dumped)
        self.assertNotIn("sig-secret", dumped)
        self.assertTrue(snapshot["report"]["rate_limited"])
        self.assertTrue(snapshot["report"]["rate_limit_exhausted"])
        self.assertEqual(snapshot["report"]["rate_limit_events"], 4)
        self.assertEqual(snapshot["report"]["rate_limit_waits"], 3)
        self.assertEqual(snapshot["report"]["requests_succeeded"], 1)
        self.assertEqual([item["attempt"] for item in snapshot["report"]["activities"]], [1, 1, 2, 3, 4])
        self.assertEqual(snapshot["report"]["passes_completed"], 1)
        self.assertEqual(snapshot["report"]["reward_mix_id"], client.REQUISITION_MIX_ID)
        self.assertEqual(snapshot["session_test_runs"], 1)
        self.assertIn("继续用当前会话测试", widget_texts(app.body))
        app._return_to_preview()
        self.assertEqual(app.phase, "preview")
        self.assertEqual(app.token, TOKEN)
        self.assertEqual(app.keyblock, BLOCK)
        self.assertEqual(app.session_runs, 1)
        self.assertIn("同一会话可继续测试", app.status_title.cget("text"))
        self.assertIn("已发起 1 次", app.status_title.cget("text"))
        self.assertTrue(app.report["rate_limit_exhausted"])
        app._reset_to_start()
        self.assertEqual(app.passes_var.get(), "1")
        self.assertEqual(app.pass_interval_var.get(), f"{gui.DEFAULT_PASS_INTERVAL_SECONDS:g}")
        self.assertEqual(app.reward_choice_var.get(), gui.DEFAULT_REWARD_LABEL)

    def test_invalid_repeat_plan_blocks_send_without_network(self) -> None:
        app = self.app
        app.token = TOKEN
        app.keyblock = BLOCK
        app.phase = "preview"
        app._render()
        # Spinbox clamps values set before it exists; user edits happen after render.
        app.passes_var.set("0")
        with mock.patch.object(gui.messagebox, "showwarning") as warn, \
             mock.patch.object(gui.messagebox, "askyesno") as ask:
            app._confirm_and_send()
        warn.assert_called_once()
        ask.assert_not_called()
        self.assertEqual(self.backend.redeem_calls, [])
        self.assertEqual(app.phase, "preview")

    def test_gui_reward_options_show_only_three_canonical_rewards(self) -> None:
        self.assertEqual([mix_id for mix_id, _label in gui.REWARD_OPTIONS],
                         [2254107389, 1276729503, 3608481516])
        self.assertEqual(set(gui.REWARD_LABELS), {2254107389, 1276729503, 3608481516})
        self.assertNotIn(client.MEDALS_TOTAL_MIX_ID, gui.REWARD_LABELS)
        for mix_id, label in gui.REWARD_OPTIONS:
            self.assertIn(str(mix_id), label)
            self.assertIn(str(client.activity_for_reward_mix(mix_id)), label)
            self.assertEqual(gui.reward_mix_from_label(label), mix_id)
        medal_label = gui.REWARD_LABELS[client.MEDALS_AVAILABLE_MIX_ID]
        self.assertNotIn(str(client.MEDALS_TOTAL_MIX_ID), medal_label)
        for bad in ("not a reward option", "奖章累计总数 · mixId 2398121714 · 同一活动 170839374（别名）"):
            with self.assertRaises(ValueError):
                gui.reward_mix_from_label(bad)

    def test_medal_choice_selects_one_activity_and_explains_response_pair(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        self.assertIsNotNone(getattr(app, "reward_combo", None))
        self.assertEqual(str(app.reward_combo.cget("state")), "readonly")
        self.assertEqual(tuple(app.reward_combo.cget("values")), tuple(label for _mix, label in gui.REWARD_OPTIONS))
        self.assertEqual(len(app.reward_combo.cget("values")), 3)
        self.assertEqual(app._selected_reward_mix_id(), client.DEFAULT_REWARD_MIX_ID)
        self.backend.report = sample_report(client.MEDALS_AVAILABLE_MIX_ID)
        app.reward_choice_var.set(gui.REWARD_LABELS[client.MEDALS_AVAILABLE_MIX_ID])
        self.assertEqual(app._selected_reward_mix_id(), client.MEDALS_AVAILABLE_MIX_ID)
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask:
            app._confirm_and_send()
        ask.assert_called_once()
        message = ask.call_args.kwargs.get("message", "")
        self.assertIn("1276729503", message)
        self.assertIn("2398121714", message)
        self.assertIn("170839374", message)
        self.assertIn("每轮仅 1 条签名 POST", message)
        self.assertIn("只发送活动 170839374 一次", message)
        self.assertIn("一次发奖的两项记账", message)
        self.assertIn("不是两次奖励", message)
        self.assertNotIn("选其中任意一项", message)
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        call = self.backend.redeem_calls[0]
        self.assertEqual(call["reward_mix_id"], client.MEDALS_AVAILABLE_MIX_ID)
        self.assertEqual(call["passes"], 1)
        self.assertNotIn("activities", call)
        self.assertEqual(app.report["requests_sent"], 1)
        self.assertEqual([r["mixId"] for r in app.report["activities"][0]["rewards"]], [1276729503, 2398121714])
        tree = app._body_refs["result_tree"]
        values = [tree.item(item_id, "values") for item_id in tree.get_children()]
        self.assertEqual(len(values), 1)
        self.assertIn("170839374", str(values[0][2]))
        self.assertIn("1276729503 × 2", values[0][6])
        self.assertIn("2398121714 × 2", values[0][6])
        diag = "\n".join(app.diag_lines)
        self.assertIn("reward_mix_id=1276729503, activity_id=170839374", diag)
        self.assertIn("reward_mix_id=1276729503", diag[diag.rfind("[send] finished"):])

    def test_invalid_gui_reward_selection_blocks_send_without_network(self) -> None:
        app = self.app
        app.token = TOKEN
        app.keyblock = BLOCK
        app.phase = "preview"
        app._render()
        app.reward_choice_var.set("未知奖励")
        with mock.patch.object(gui.messagebox, "showwarning") as warn, \
             mock.patch.object(gui.messagebox, "askyesno") as ask:
            app._confirm_and_send()
        warn.assert_called_once()
        ask.assert_not_called()
        self.assertEqual(self.backend.redeem_calls, [])
        self.assertEqual(app.phase, "preview")

    def test_stop_sending_sets_cancel_event_between_passes(self) -> None:
        app = self.app
        app.token = TOKEN
        app.keyblock = BLOCK
        app.phase = "preview"
        app.passes_var.set("3")
        app._render()
        original = threading.Event()
        app.send_cancel_event = original
        app.active_kind = "send"
        app.busy = True
        app.phase = "sending"
        app.send_passes_requested = 3
        app.send_reward_mix_id = client.DEFAULT_REWARD_MIX_ID
        app._render()
        self.assertIn("每轮仅发送所选 mixId 2254107389", app.status_detail.cget("text"))
        app._cancel_sending()
        self.assertTrue(original.is_set())
        self.assertIn("停止后续轮次", app.status_title.cget("text"))
        self.assertEqual(str(app._body_refs["stop_send_btn"].cget("state")), "disabled")
        app.busy = False
        app.active_kind = None

    def test_burst_confirm_uses_batch_controls_and_passes_all_policy_kwargs(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        self.backend.report = sample_report()
        app.send_mode_var.set(dict(gui.SEND_MODE_OPTIONS)["burst"])
        # Steady-only values are ignored in burst, even if stale/invalid programmatically.
        app.passes_var.set("not-a-round-count")
        app.pass_interval_var.set("-9")
        app.batch_size_var.set("2")
        app.batch_count_var.set("3")
        app.batch_cooldown_var.set("60")
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask:
            app._confirm_and_send()
        ask.assert_called_once()
        title = ask.call_args.kwargs.get("title", "")
        message = ask.call_args.kwargs.get("message", "")
        self.assertIn("确认短间隔连发：每批 2 条 × 3 批 = 6 轮", title)
        self.assertIn("每批 2 条 × 3 批 = 总轮数 6", message)
        self.assertIn("每个满批后（下一批前）冷却 60 秒", message)
        self.assertIn("最多 3 次等待/次运行", message)
        self.assertIn("不会同时发送另外两个活动", message)
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        call = self.backend.redeem_calls[0]
        self.assertEqual(call["token"], TOKEN)
        self.assertEqual((call["passes"], call["send_mode"], call["batch_size"]), (6, "burst", 2))
        self.assertEqual((call["batch_cooldown"], call["pass_interval"]), (60.0, gui.DEFAULT_PASS_INTERVAL_SECONDS))
        self.assertEqual((call["rate_limit_cooldown"], call["max_rate_limit_retries"]), (65.0, 3))
        self.assertEqual(call["reward_mix_id"], client.DEFAULT_REWARD_MIX_ID)
        self.assertIsInstance(call["cancel_event"], threading.Event)
        self.assertTrue(callable(call["progress"]))
        self.assertEqual(app.send_mode, "burst")
        self.assertEqual((app.send_batch_size, app.send_batch_cooldown), (2, 60.0))
        diag = "\n".join(app.diag_lines)
        self.assertIn("mode=burst, pass_interval=ignored, batch_size=2, batch_count=3, batch_cooldown=60.0", diag)
        self.assertNotIn(TOKEN, diag)
        app._reset_to_start()
        self.assertEqual(app.send_mode_var.get(), dict(gui.SEND_MODE_OPTIONS)["steady"])
        self.assertEqual(app.batch_size_var.get(), str(gui.DEFAULT_BATCH_SIZE))
        self.assertEqual(app.batch_count_var.get(), str(gui.DEFAULT_BATCH_COUNT))
        self.assertEqual(app.batch_cooldown_var.get(), f"{gui.DEFAULT_BATCH_COOLDOWN_SECONDS:g}")
        self.assertEqual(app.passes_var.get(), "1")
        self.assertEqual(app.send_mode, "steady")
        self.assertIsNone(app.send_batch_size)

    def test_preview_actions_stay_visible_and_content_scrolls_at_short_heights(self) -> None:
        app = self.app
        app.token = TOKEN; app.keyblock = BLOCK; app.token_sha8 = "b4439003"
        app.phase = "preview"
        app._set_token_close_hint(True)
        self.root.deiconify()
        app._render()
        for geometry in ("880x700", "960x830", "1280x900"):
            with self.subTest(geometry=geometry):
                self.root.geometry(geometry)
                self.root.update_idletasks(); self.root.update(); self.root.update_idletasks(); self.root.update()
                button = app._body_refs["send_btn"]
                self.assertEqual(button.cget("text"), "确认发送（按上方轮数）")
                self.assertTrue(button.winfo_ismapped(), "primary send action must be mapped")
                top = button.winfo_rooty() - self.root.winfo_rooty()
                bottom = top + button.winfo_height()
                self.assertGreaterEqual(top, 0)
                self.assertLessEqual(bottom, self.root.winfo_height(), "primary send action must fit in the visible window")
                canvas = app._preview_canvas
                self.assertIsNotNone(canvas)
                self.assertTrue(canvas.winfo_ismapped())
                bbox = canvas.bbox("all")
                self.assertIsNotNone(bbox)
                self.assertGreater(bbox[3] - bbox[1], canvas.winfo_height(), "test geometry must exercise scrolling")
                canvas.yview_moveto(0.0); self.root.update_idletasks(); self.root.update()
                before = canvas.yview()
                app.batch_size_spin.event_generate("<MouseWheel>", delta=-120)
                self.root.update_idletasks(); self.root.update()
                after = canvas.yview()
                self.assertGreater(after[0], before[0], "wheel must scroll the preview content")
                canvas.yview_moveto(1.0); self.root.update_idletasks(); self.root.update()
                self.assertAlmostEqual(canvas.yview()[1], 1.0, places=3)
                self.assertTrue(button.winfo_ismapped(), "scrolling must not move the pinned send action")
                self.assertEqual(top, button.winfo_rooty() - self.root.winfo_rooty())
                self.assertEqual(app.batch_size_var.get(), "8", "wheel scrolling must not edit the Spinbox")
        self.root.withdraw()

    def test_mode_switches_disable_irrelevant_controls_and_show_derived_total(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        def state(widget): return str(widget.cget("state"))
        # Default is steady: only rounds + per-round interval are editable.
        self.assertEqual(tuple(state(w) for w in (app.passes_spin, app.interval_spin)), ("normal", "normal"))
        self.assertEqual(tuple(state(w) for w in (app.batch_size_spin, app.batch_count_spin, app.batch_cooldown_spin)), ("disabled", "disabled", "disabled"))
        self.assertEqual(app.total_rounds_var.get(), "")
        # Burst: rounds/interval are disabled; batch inputs are enabled and rounds are derived.
        app.send_mode_var.set(dict(gui.SEND_MODE_OPTIONS)["burst"])
        self.assertEqual(tuple(state(w) for w in (app.passes_spin, app.interval_spin)), ("disabled", "disabled"))
        self.assertEqual(tuple(state(w) for w in (app.batch_size_spin, app.batch_count_spin, app.batch_cooldown_spin)), ("normal", "normal", "normal"))
        # Spinbox click ranges: total rounds/steady rounds/batch count up to 200, per-batch stays bounded at 20.
        self.assertEqual(tuple(int(float(w.cget("to"))) for w in (app.passes_spin, app.batch_size_spin, app.batch_count_spin)), (200, 20, 200))
        app.batch_size_var.set("3")
        app.batch_count_var.set("2")
        self.assertEqual(app.total_rounds_var.get(), "总轮数 = 每批 3 条 × 2 批 = 6 轮")
        app.batch_size_var.set("8")
        app.batch_count_var.set("2")
        self.assertEqual(app.total_rounds_var.get(), "总轮数 = 每批 8 条 × 2 批 = 16 轮")
        app.batch_size_var.set("9")
        app.batch_count_var.set("3")
        self.assertEqual(app.total_rounds_var.get(), "总轮数 = 每批 9 条 × 3 批 = 27 轮")
        app.batch_size_var.set("19")
        app.batch_count_var.set("11")
        self.assertIn("总轮数 = 每批 19 条 × 11 批 = 209 轮（超过 200 轮上限）", app.total_rounds_var.get())
        app.batch_size_var.set("10")
        app.batch_count_var.set("20")
        self.assertEqual(app.total_rounds_var.get(), "总轮数 = 每批 10 条 × 20 批 = 200 轮")
        app.batch_size_var.set("x")
        self.assertIn("请输入整数", app.total_rounds_var.get())
        # Back to steady: batch inputs become disabled and derived label is cleared; values are retained.
        app.batch_size_var.set("8"); app.batch_count_var.set("2")
        app.send_mode_var.set(dict(gui.SEND_MODE_OPTIONS)["steady"])
        self.assertEqual(tuple(state(w) for w in (app.passes_spin, app.interval_spin)), ("normal", "normal"))
        self.assertEqual(tuple(state(w) for w in (app.batch_size_spin, app.batch_count_spin, app.batch_cooldown_spin)), ("disabled", "disabled", "disabled"))
        self.assertEqual(app.total_rounds_var.get(), "")
        self.assertEqual((app.batch_size_var.get(), app.batch_count_var.get(), app.batch_cooldown_var.get()), ("8", "2", "65"))

    def test_invalid_burst_controls_block_confirmation_without_network(self) -> None:
        app = self.app
        app.token = TOKEN; app.keyblock = BLOCK; app.phase = "preview"
        app._render()
        app.send_mode_var.set(dict(gui.SEND_MODE_OPTIONS)["burst"])
        cases = [("2", "2", "-1"), ("2", "2", "301"), ("2", "2", "nan"), ("2", "2", "x"),
                 ("0", "2", "65"), ("21", "2", "65"), ("2", "0", "65"), ("2", "201", "65"),
                 ("1.5", "2", "65"), ("2", "x", "65"), ("3", "71", "65"), ("19", "11", "65")]
        for batch_size, batch_count, cooldown in cases:
            with self.subTest(batch_size=batch_size, batch_count=batch_count, cooldown=cooldown):
                app.batch_size_var.set(batch_size)
                app.batch_count_var.set(batch_count)
                app.batch_cooldown_var.set(cooldown)
                with mock.patch.object(gui.messagebox, "showwarning") as warn, \
                     mock.patch.object(gui.messagebox, "askyesno") as ask:
                    app._confirm_and_send()
                warn.assert_called_once()
                ask.assert_not_called()
                self.assertEqual(self.backend.redeem_calls, [])
                self.assertEqual(app.phase, "preview")
                self.assertNotIn(TOKEN, "\n".join(app.diag_lines))

    def test_single_pass_has_stop_button_and_live_429_or_batch_events_update_status(self) -> None:
        app = self.app
        app.token = TOKEN; app.keyblock = BLOCK; app.phase = "preview"
        app.passes_var.set("1"); app._render()
        app.send_passes_requested = 1
        app.send_reward_mix_id = client.DEFAULT_REWARD_MIX_ID
        app.send_cancel_event = threading.Event()
        app.active_kind = "send"; app.busy = True; app.phase = "sending"; app._render()
        self.assertIn("stop_send_btn", app._body_refs)
        self.assertEqual(str(app._body_refs["stop_send_btn"].cget("state")), "normal")
        texts = "\n".join(widget_texts(app.body))
        self.assertNotIn("遇到首个失败、空奖励或 HTTP 429 会立即停止", texts)
        app._on_send_event({"event": "cooldown", "kind": "rate_limit", "pass_index": 1, "attempt": 1, "waited_seconds": 65.0})
        self.assertIn("HTTP 429", app.status_title.cget("text"))
        self.assertIn("冷却 65 秒后重试第 1 轮", app.status_title.cget("text"))
        self.assertIn("可恢复限流", app.status_detail.cget("text"))
        self.assertIn("停止后续轮次", app.status_detail.cget("text"))
        app._on_send_event({"event": "resume", "kind": "rate_limit", "pass_index": 1, "attempt": 2})
        self.assertIn("冷却结束", app.status_title.cget("text"))
        app._on_send_event({"event": "pass_done", "pass_index": 1, "passes_completed": 1})
        self.assertIn("已完成 1/1 轮", app.status_title.cget("text"))
        app._on_send_event({"event": "cooldown", "kind": "batch", "completed_passes": 2, "next_pass_index": 3, "waited_seconds": 65.0})
        self.assertIn("已完成一批", app.status_title.cget("text"))
        self.assertIn("长冷却 65 秒", app.status_title.cget("text"))
        self.assertIn("下一轮 3", app.status_detail.cget("text"))
        diag = "\n".join(app.diag_lines)
        self.assertIn("[send] cooldown kind=rate_limit waited_seconds=65 pass=1", diag)
        self.assertIn("[send] cooldown kind=batch waited_seconds=65 pass=3", diag)
        self.assertNotIn(TOKEN, diag)
        app._cancel_sending()
        self.assertTrue(app.send_cancel_event.is_set())
        self.assertIn("正在停止后续轮次", app.status_title.cget("text"))
        self.assertEqual(str(app._body_refs["stop_send_btn"].cget("state")), "disabled")
        app._on_send_event("not-a-dict")
        app._on_send_event({"event": "unknown"})
        app.busy = False; app.active_kind = None; app.send_cancel_event = None

    def test_single_pass_stop_button_can_cancel_a_pending_cooldown_event(self) -> None:
        app = self.app
        app.token = TOKEN; app.keyblock = BLOCK; app.phase = "preview"
        app.passes_var.set("1"); app._render()
        app.send_passes_requested = 1; app.send_reward_mix_id = client.DEFAULT_REWARD_MIX_ID
        original = threading.Event(); app.send_cancel_event = original
        app.active_kind = "send"; app.busy = True; app.phase = "sending"; app._render()
        button = app._body_refs["stop_send_btn"]
        self.assertEqual(str(button.cget("state")), "normal")
        app._cancel_sending()
        self.assertTrue(original.is_set())
        self.busy = False; app.active_kind = None; app.send_cancel_event = None

    def test_gui_opt_in_capture_saves_encrypted_vault_and_reset_unchecks_it(self) -> None:
        app = self.app
        self.assertFalse(app.save_token_var.get())
        with mock.patch.object(gui.token_store, "save_token") as save:
            app.save_token_var.set(True)
            app._start_capture()
            self._pump(lambda: app.phase == "preview" and not app.busy)
        save.assert_called_once_with(TOKEN)
        self.assertTrue(app.vault_saved_for_session)
        self.assertIn("DPAPI 加密副本", app.system_status.detail)
        self.assertNotIn("只保存在进程内存", app.system_status.detail)
        diag = "\n".join(app.diag_lines)
        self.assertIn("[vault] token saved with Windows DPAPI current-user encryption", diag)
        self.assertNotIn(TOKEN, diag)
        snapshot = json.dumps(app._diagnostics_snapshot(), ensure_ascii=False)
        self.assertNotIn(TOKEN, snapshot)
        self.assertNotIn("token_encrypted", snapshot)
        app._reset_to_start()
        self.assertFalse(app.save_token_var.get())
        self.assertFalse(app.vault_saved_for_session)

    def test_gui_opt_in_vault_failure_keeps_session_and_warns_without_secret(self) -> None:
        app = self.app
        with mock.patch.object(gui.token_store, "save_token", side_effect=gui.token_store.TokenStoreError("could not write the encrypted token vault")):
            app.save_token_var.set(True)
            app._start_capture()
            self._pump(lambda: app.phase == "preview" and not app.busy)
        self.assertEqual(app.token, TOKEN)
        self.assertFalse(app.vault_saved_for_session)
        self.assertIn("未能写入加密保险库", app.info_message or "")
        self.assertIn("只保存在进程内存", app.system_status.detail)
        diag = "\n".join(app.diag_lines)
        self.assertIn("[vault] encrypted save failed: could not write the encrypted token vault", diag)
        self.assertNotIn(TOKEN, diag + app.info_message)
        self.assertEqual(self.backend.redeem_calls, [])

    def test_saved_token_buttons_only_when_vault_exists(self) -> None:
        app = self.app
        with mock.patch.object(gui.token_store, "vault_metadata", return_value={"exists": False}):
            app._render()
            texts = widget_texts(app.body)
        self.assertNotIn("复用已保存 token（先探活）", texts)
        self.assertNotIn("删除已保存 token", texts)
        meta = {"exists": True, "readable": True, "token_sha8": gui.token_sha8(TOKEN), "saved_utc": "2026-12-30T00:00:00+00:00"}
        with mock.patch.object(gui.token_store, "vault_metadata", return_value=meta):
            app._render()
            texts = widget_texts(app.body)
            self.assertEqual(str(app._body_refs["delete_saved_token_btn"].cget("state")), "normal")
        self.assertIn("复用已保存 token（先探活）", texts)
        self.assertIn("删除已保存 token", texts)
        self.assertIn("加密保存 token 到本地", "\n".join(texts))
        self.assertIn("已保存 token：", "\n".join(texts))
        # Unreadable/corrupt vaults can still be displayed and explicitly deleted, but stay disabled while busy.
        with mock.patch.object(gui.token_store, "vault_metadata", return_value={"exists": True, "readable": False}):
            app.busy = True
            app._render()
            self.assertEqual(str(app._body_refs["delete_saved_token_btn"].cget("state")), "disabled")
            texts = widget_texts(app.body)
        self.assertIn("文件存在但无法读取或格式不支持", "\n".join(texts))
        self.assertIn("删除已保存 token", texts)
        # Cleanup/recheck state cannot reuse the vault, but the local delete action stays available.
        app.busy = False
        app.system_status = gm.SystemStatus("needs_cleanup", "检测到遗留状态", "请先清理", False, True, None)
        with mock.patch.object(gui.token_store, "vault_metadata", return_value=meta):
            app._render()
            texts = widget_texts(app.body)
            self.assertEqual(str(app._body_refs["delete_saved_token_btn"].cget("state")), "normal")
        self.assertIn("删除已保存 token", texts)
        self.assertNotIn("复用已保存 token（先探活）", texts)
        self.assertIn("清理残留", texts)

    def test_delete_saved_token_confirmation_cancel_success_and_absent_are_isolated(self) -> None:
        app = self.app
        digest = gui.token_sha8(TOKEN)
        state = {"meta": {"exists": True, "readable": True, "token_sha8": digest, "saved_utc": "2026-12-30T00:00:00+00:00"}}
        def metadata():
            return dict(state["meta"])
        def remove():
            if not state["meta"].get("exists"):
                return False
            state["meta"] = {"exists": False}
            return True
        app.save_token_var.set(True)
        app.token = TOKEN; app.keyblock = BLOCK; app.token_sha8 = digest
        app.vault_saved_for_session = True
        with mock.patch.object(gui.token_store, "vault_metadata", side_effect=metadata), \
             mock.patch.object(gui.token_store, "delete_token", side_effect=remove) as delete, \
             mock.patch.object(gui.messagebox, "askyesno", return_value=False) as ask:
            app._render()
            self.assertIn("删除已保存 token", widget_texts(app.body))
            app._delete_saved_token()  # cancel: default-No question, nothing deleted or reset
            ask.assert_called_once()
            prompt = ask.call_args.kwargs.get("message", "")
            self.assertEqual(ask.call_args.kwargs.get("default"), "no")
            self.assertIn("永久删除", prompt)
            self.assertIn(f"sha8={digest}", prompt)
            self.assertIn("不会撤销服务器会话", prompt)
            self.assertIn("当前内存中的会话", prompt)
            self.assertNotIn(TOKEN, prompt)
            delete.assert_not_called()
            self.assertTrue(state["meta"]["exists"])
            self.assertTrue(app.save_token_var.get() and app.vault_saved_for_session)
            self.assertIs(app.token, TOKEN)
            self.assertEqual(app.keyblock, BLOCK)
            self.assertIn("[ui] saved-token delete cancelled", "\n".join(app.diag_lines))
            # Confirm: only the saved vault and its auto-save opt-in are cleared.
            ask.return_value = True
            ask.reset_mock()
            app._delete_saved_token()
            ask.assert_called_once()
            delete.assert_called_once_with()
            self.assertEqual(app.token, TOKEN)
            self.assertEqual(app.keyblock, BLOCK)
            self.assertEqual(app.token_sha8, digest)
            self.assertFalse(app.save_token_var.get())
            self.assertFalse(app.vault_saved_for_session)
            self.assertIn("已删除保存的 token 保险库", app.info_message or "")
            self.assertIn("已删除保存的 token 保险库", app.status_detail.cget("text"))
            self.assertNotIn("删除已保存 token", widget_texts(app.body))
            self.assertNotIn("复用已保存 token（先探活）", widget_texts(app.body))
            diag = "\n".join(app.diag_lines)
            self.assertIn("[ui] saved-token delete requested", diag)
            self.assertIn("[vault] saved token delete result removed=True", diag)
            self.assertNotIn(TOKEN, diag + (app.info_message or "") + "\n".join(widget_texts(app.body)))
            # A second click / an already absent vault is a harmless no-op without another dialog.
            ask.reset_mock()
            app._delete_saved_token()
            ask.assert_not_called()
            self.assertEqual(delete.call_count, 1)
            self.assertIn("没有可删除的已保存 token", app.info_message or "")

    def test_delete_saved_token_failure_keeps_vault_and_never_leaks_secret(self) -> None:
        app = self.app
        digest = gui.token_sha8(TOKEN)
        meta = {"exists": True, "readable": True, "token_sha8": digest, "saved_utc": "2026-12-30T00:00:00+00:00"}
        app.save_token_var.set(True); app.vault_saved_for_session = True
        secret_error = "could not delete synthetic-secret"
        with mock.patch.object(gui.token_store, "vault_metadata", return_value=meta), \
             mock.patch.object(gui.token_store, "delete_token", side_effect=gui.token_store.TokenStoreError(secret_error)) as delete, \
             mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask, \
             mock.patch.object(gui.messagebox, "showerror") as error:
            app._render()
            app.busy = True
            app._delete_saved_token()  # busy guard
            ask.assert_not_called(); delete.assert_not_called(); error.assert_not_called()
            app.busy = False
            app._delete_saved_token()
        ask.assert_called_once()
        delete.assert_called_once_with()
        error.assert_called_once()
        self.assertEqual(error.call_args.args[0], "删除失败")
        detail = error.call_args.args[1]
        self.assertIn("无法删除已保存的 token", detail)
        self.assertIn("token delete", detail)
        self.assertNotIn("synthetic-secret", detail + "\n".join(app.diag_lines) + (app.info_message or ""))
        self.assertNotIn(TOKEN, detail + "\n".join(app.diag_lines) + "\n".join(widget_texts(app.body)))
        self.assertTrue(app.save_token_var.get())
        self.assertTrue(app.vault_saved_for_session)
        self.assertEqual(app.phase, "start")
        self.assertIn("删除已保存 token", widget_texts(app.body))
        self.assertIn("[vault] delete failed: TokenStoreError", "\n".join(app.diag_lines))

    def test_saved_token_reuse_probes_in_worker_then_previews_without_sending(self) -> None:
        app = self.app
        meta = {"exists": True, "readable": True, "token_sha8": gui.token_sha8(TOKEN), "saved_utc": "2026-12-30T00:00:00+00:00"}
        probe_result = {"state": "valid", "status": 200, "hash_status": "SignatureValid",
                        "elapsed_seconds": 0.1, "network_error": None, "retry_after": None,
                        "path": client.TOKEN_PROBE_PATH, "token_sha8": gui.token_sha8(TOKEN)}
        with mock.patch.object(gui.token_store, "vault_metadata", return_value=meta), \
             mock.patch.object(gui.token_store, "load_token", return_value=TOKEN) as load, \
             mock.patch.object(gui, "probe_token", return_value=probe_result) as probe:
            app._render()
            self.assertIn("复用已保存 token（先探活）", widget_texts(app.body))
            app._reuse_saved_token()
            self._pump(lambda: app.phase == "preview" and not app.busy)
            load.assert_called_once_with()
            probe.assert_called_once_with(token=TOKEN, keyblock=BLOCK, timeout=gui.REQUEST_TIMEOUT)
            self.assertEqual(self.backend.preview_calls, [None])
            self.assertEqual(self.backend.capture_calls, [])
            self.assertEqual(self.backend.redeem_calls, [])
            self.assertEqual(app.token, TOKEN)
            self.assertEqual(app.token_sha8, gui.token_sha8(TOKEN))
            self.assertEqual(app.keyblock, BLOCK)
            self.assertEqual(app.capture_outcome["source"], "vault")
            self.assertEqual(app.capture_outcome["probe_state"], "valid")
            self.assertIn("预演已就绪", app.status_title.cget("text"))
            diag = "\n".join(app.diag_lines)
            self.assertIn("[vault] saved token probe valid; signing material loaded; no reward request sent", diag)
            self.assertNotIn(TOKEN, diag)
            self.backend.report = sample_report()
            with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask:
                app._confirm_and_send()
            self._pump(lambda: app.phase == "result" and not app.busy)
            ask.assert_called_once()
            self.assertEqual(len(self.backend.redeem_calls), 1)
            self.assertEqual(self.backend.redeem_calls[0]["token"], TOKEN)
            self.assertEqual(probe.call_count, 1)

    def test_saved_token_invalid_or_unknown_returns_to_start_without_reward_send(self) -> None:
        app = self.app
        cases = [("invalid", 401, "已失效", "不要再用它发送"), ("unknown", 429, "暂时无法确认", "不等于失效"),
                 ("unknown", None, "暂时无法确认", "不等于失效")]
        for state, status, needle1, needle2 in cases:
            with self.subTest(state=state, status=status):
                probe_result = {"state": state, "status": status, "hash_status": None, "elapsed_seconds": 0.1,
                                "network_error": None, "retry_after": None, "path": client.TOKEN_PROBE_PATH,
                                "token_sha8": gui.token_sha8(TOKEN)}
                with mock.patch.object(gui.token_store, "load_token", return_value=TOKEN) as load, \
                     mock.patch.object(gui, "probe_token", return_value=probe_result) as probe:
                    app._reuse_saved_token()
                    self._pump(lambda: not app.busy and app.info_message is not None)
                load.assert_called_once_with()
                probe.assert_called_once()
                self.assertEqual(app.phase, "start")
                self.assertIsNone(app.token)
                self.assertIsNone(app.keyblock)
                self.assertIn(needle1, app.info_message or "")
                self.assertIn(needle2, app.info_message or "")
                self.assertEqual(self.backend.redeem_calls, [])
                self.assertEqual(self.backend.capture_calls, [])
                diag = "\n".join(app.diag_lines)
                self.assertIn(f"probe state={state} status={status}", diag)
                self.assertNotIn(TOKEN, diag + (app.info_message or ""))

    def test_saved_token_load_failure_shows_generic_error_and_never_probes_or_sends(self) -> None:
        app = self.app
        with mock.patch.object(gui.token_store, "load_token", side_effect=gui.token_store.TokenStoreError("cannot decrypt synthetic-secret")) as load, \
             mock.patch.object(gui, "probe_token", side_effect=AssertionError("must not probe")) as probe:
            app._reuse_saved_token()
            self._pump(lambda: not app.busy and app.info_message is not None)
        load.assert_called_once_with()
        probe.assert_not_called()
        self.assertEqual(app.phase, "start")
        self.assertIsNone(app.token)
        self.assertIn("无法复用已保存的 token", app.info_message or "")
        self.assertNotIn("synthetic-secret", (app.info_message or "") + "\n".join(app.diag_lines))
        self.assertIn("[vault] reuse failed: TokenStoreError", "\n".join(app.diag_lines))
        self.assertEqual(self.backend.redeem_calls, [])
        self.assertEqual(self.backend.capture_calls, [])
        self.assertEqual(self.backend.preview_calls, [])

    def test_one_capture_runs_multiple_tests_with_same_session_and_different_plans(self) -> None:
        app = self.app
        self.assertEqual(gui.STEPS, ("1  获取会话", "2  预演设置", "3  发送 / 结果"))
        self.assertEqual(gui.STEP_SEPARATORS, ("  →  ", "  ⇄  "))
        self.assertEqual(len(app.step_labels), 3)
        self.assertEqual(app.session_runs, 0)
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        self.assertEqual(app.step_labels[1].cget("fg"), gui.COLORS["accent"])
        initial_texts = widget_texts(app.body)
        self.assertIn("同一会话的测试设置（可反复调整，无需重新抓取）", initial_texts)
        self.assertIn("确认发送（按上方轮数）", initial_texts)
        self.assertIn("结束并清除会话", initial_texts)
        # First test: one super-credit pass on the freshly captured session.
        first_report = sample_report()
        self.backend.report = first_report
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask:
            app._confirm_and_send()
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(len(self.backend.capture_calls), 1)
        self.assertEqual(len(self.backend.preview_calls), 1)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        self.assertEqual((app.token, app.keyblock, app.session_runs), (TOKEN, BLOCK, 1))
        self.assertEqual(app.step_labels[2].cget("fg"), gui.COLORS["accent"])
        result_texts = widget_texts(app.body)
        self.assertIn("第 1 次测试 · 发送完成：1/1 轮 · HTTP 尝试 1 条（含429）· 成功 1 条", result_texts)
        self.assertIn("继续用当前会话测试", result_texts)
        self.assertIn("结束并清除会话", result_texts)
        self.assertIn("保存脱敏诊断…", result_texts)
        self.assertNotIn("完成", result_texts)
        self.assertTrue(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")
        # Return to the test settings without recapturing, reloading or clearing the session.
        app._return_to_preview()
        self.assertEqual(app.phase, "preview")
        self.assertFalse(app.busy)
        self.assertEqual((app.token, app.keyblock, app.token_sha8), (TOKEN, BLOCK, gui.token_sha8(TOKEN)))
        self.assertEqual(app.session_runs, 1)
        self.assertIs(app.report, first_report)
        self.assertEqual(len(self.backend.capture_calls), 1)
        self.assertEqual(len(self.backend.preview_calls), 1)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        self.assertTrue(app.token_close_hint_visible)
        self.assertEqual(app.token_close_hint.winfo_manager(), "pack")
        self.assertEqual(app.step_labels[1].cget("fg"), gui.COLORS["accent"])
        self.assertIn("同一会话可继续测试", app.status_title.cget("text"))
        self.assertIn("已发起 1 次", app.status_title.cget("text"))
        self.assertIn("不会因一次测试结束而失效", app.status_detail.cget("text"))
        self.assertNotIn("尚未发送任何请求", app.status_title.cget("text"))
        preview_texts = widget_texts(app.body)
        self.assertIn("本会话已发起 1 次测试，token仍在内存中", "\n".join(preview_texts))
        self.assertIn("确认再次发送（按上方设置）", preview_texts)
        self.assertIn("结束并清除会话", preview_texts)
        self.assertNotIn(TOKEN, app.status_title.cget("text") + app.status_detail.cget("text") + "\n".join(preview_texts))
        # Edit the existing controls, then run a second, different plan on the same token/keyblock.
        app.reward_choice_var.set(gui.REWARD_LABELS[client.REQUISITION_MIX_ID])
        app.send_mode_var.set(dict(gui.SEND_MODE_OPTIONS)["burst"])
        app.passes_var.set("3")  # disabled and ignored in burst
        app.batch_size_var.set("3")
        app.batch_count_var.set("2")
        app.batch_cooldown_var.set("60")
        app.pass_interval_var.set("11")
        second_report = sample_report(client.REQUISITION_MIX_ID)
        second_report.update({"passes_requested": 6, "passes_completed": 6, "activity_total": 6,
                              "requests_sent": 6, "requests_succeeded": 6, "send_mode": "burst",
                              "batch_size": 3, "batch_count": 2, "batch_cooldown_seconds": 60.0,
                              "pass_interval_seconds": None})
        self.backend.report = second_report
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True) as second_ask:
            app._confirm_and_send()
        self.assertEqual(second_ask.call_args.kwargs.get("default"), "no")
        second_message = second_ask.call_args.kwargs.get("message", "")
        self.assertIn("每批 3 条 × 2 批 = 6 轮", second_ask.call_args.kwargs.get("title", ""))
        self.assertIn("每批 3 条 × 2 批 = 总轮数 6", second_message)
        self.assertIn("每个满批后（下一批前）冷却 60 秒", second_message)
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(len(self.backend.capture_calls), 1)
        self.assertEqual(len(self.backend.preview_calls), 1)
        self.assertEqual(len(self.backend.redeem_calls), 2)
        first_call, second_call = self.backend.redeem_calls
        self.assertEqual(first_call["token"], second_call["token"])
        self.assertEqual(first_call["keyblock"], second_call["keyblock"])
        self.assertEqual((first_call["reward_mix_id"], first_call["send_mode"], first_call["passes"]), (client.DEFAULT_REWARD_MIX_ID, "steady", 1))
        self.assertEqual((second_call["reward_mix_id"], second_call["send_mode"], second_call["passes"]), (client.REQUISITION_MIX_ID, "burst", 6))
        self.assertEqual((second_call["batch_size"], second_call["batch_cooldown"], second_call["pass_interval"]), (3, 60.0, gui.DEFAULT_PASS_INTERVAL_SECONDS))
        self.assertEqual(app.session_runs, 2)
        self.assertIs(app.report, second_report)
        self.assertTrue(app.token_close_hint_visible)
        final_texts = widget_texts(app.body)
        self.assertIn("第 2 次测试 · 发送完成：6/6 轮 · HTTP 尝试 6 条（含429）· 成功 6 条", final_texts)
        self.assertIn("继续用当前会话测试", final_texts)
        self.assertIn("[ui] retest requested: reusing in-memory session sha8=" + gui.token_sha8(TOKEN), "\n".join(app.diag_lines))
        self.assertIn("runs_started=1; no capture/load/request performed", "\n".join(app.diag_lines))
        self.assertIn("session_run=2", "\n".join(app.diag_lines))
        snapshot = app._diagnostics_snapshot()
        dumped = json.dumps(snapshot, ensure_ascii=False)
        self.assertEqual(snapshot["session_test_runs"], 2)
        self.assertEqual(snapshot["report"]["reward_mix_id"], client.REQUISITION_MIX_ID)
        self.assertEqual(snapshot["report"]["batch_count"], 2)
        self.assertNotIn(TOKEN, dumped)
        self.assertNotIn("sig-secret", dumped)
        app._reset_to_start()
        self.assertEqual((app.token, app.keyblock, app.session_runs), (None, None, 0))

    def test_send_exception_keeps_in_memory_session_and_returns_to_preview(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        self.backend.redeem_error = RuntimeError("synthetic send boom")
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            app._confirm_and_send()
        self._pump(lambda: app.phase == "send_error" and not app.busy)
        self.assertEqual(app.session_runs, 1)
        self.assertEqual((app.token, app.keyblock), (TOKEN, BLOCK))
        self.assertIsNone(app.report)
        self.assertIsNotNone(app.send_error)
        self.assertTrue(app.token_close_hint_visible)
        texts = widget_texts(app.body)
        self.assertIn("返回预演（保留当前会话）", texts)
        self.assertIn("结束并清除会话", texts)
        self.assertIn("保存脱敏诊断…", texts)
        self.assertIn("不会自动再次请求，也不会消耗或吊销 token", "\n".join(texts))
        self.assertIn("[send] failed: RuntimeError: synthetic send boom", "\n".join(app.diag_lines))
        self.assertNotIn(TOKEN, "\n".join(app.diag_lines))
        app._return_to_preview()
        self.assertEqual(app.phase, "preview")
        self.assertEqual((app.token, app.keyblock, app.session_runs), (TOKEN, BLOCK, 1))
        self.assertIsNone(app.send_error)
        self.assertIsNone(app.error_view)
        self.assertIsNone(app.report)
        self.assertEqual(len(self.backend.capture_calls), 1)
        self.assertEqual(len(self.backend.preview_calls), 1)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        self.assertIn("同一会话可继续测试", app.status_title.cget("text"))
        self.assertEqual(app.step_labels[1].cget("fg"), gui.COLORS["accent"])
        # Now a later send can succeed on the same captured token and signing block.
        self.backend.redeem_error = None
        self.backend.report = sample_report()
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            app._confirm_and_send()
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertEqual(app.session_runs, 2)
        self.assertEqual(len(self.backend.redeem_calls), 2)
        self.assertEqual(self.backend.redeem_calls[1]["token"], TOKEN)
        self.assertEqual(len(self.backend.capture_calls), 1)
        self.assertEqual(len(self.backend.preview_calls), 1)
        self.assertIn("已完成", app.status_title.cget("text"))

    def test_end_session_requests_confirmation_and_never_deletes_saved_vault(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        app.vault_saved_for_session = True
        with mock.patch.object(gui.token_store, "delete_token", side_effect=AssertionError("must not delete saved vault")) as delete, \
             mock.patch.object(gui.messagebox, "askyesno", return_value=False) as ask:
            app._request_end_session()
        delete.assert_not_called()
        ask.assert_called_once()
        self.assertEqual(ask.call_args.kwargs.get("default"), "no")
        self.assertIn("结束并清除会话", ask.call_args.kwargs.get("title", ""))
        self.assertIn("DPAPI 加密保险库不会被删除", ask.call_args.kwargs.get("message", ""))
        self.assertEqual((app.phase, app.token, app.keyblock, app.session_runs), ("preview", TOKEN, BLOCK, 0))
        self.assertTrue(app.token_close_hint_visible)
        # Busy UI cannot be ended underneath an active operation.
        app.busy = True
        with mock.patch.object(gui.messagebox, "askyesno") as busy_ask:
            app._request_end_session()
        busy_ask.assert_not_called()
        self.assertEqual(app.token, TOKEN)
        app.busy = False
        with mock.patch.object(gui.token_store, "delete_token", side_effect=AssertionError("must not delete saved vault")) as delete2, \
             mock.patch.object(gui.messagebox, "askyesno", return_value=True) as ask2:
            app._request_end_session()
        delete2.assert_not_called()
        ask2.assert_called_once()
        self.assertEqual(app.phase, "start")
        self.assertIsNone(app.token)
        self.assertIsNone(app.keyblock)
        self.assertEqual(app.session_runs, 0)
        self.assertFalse(app.vault_saved_for_session)
        self.assertFalse(app.token_close_hint_visible)
        self.assertEqual(app.passes_var.get(), "1")
        self.assertEqual(app.reward_choice_var.get(), gui.DEFAULT_REWARD_LABEL)
        self.assertEqual(len(self.backend.capture_calls), 1)
        self.assertIn("[ui] user ended session; clearing in-memory token and signing material", "\n".join(app.diag_lines))
        # With no in-memory token there is nothing to confirm.
        with mock.patch.object(gui.messagebox, "askyesno") as idle_ask:
            app._request_end_session()
        idle_ask.assert_not_called()
        self.assertEqual(app.phase, "start")

    def test_invalid_token_result_blocks_retest_and_offers_clear_to_recapture(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        rejected = sample_report()
        rejected.update({"ok": False, "requests_succeeded": 0, "stopped_reason": "not_accepted", "passes_completed": 0})
        rejected["activities"][0].update({"status": 401, "hash_status": None, "accepted": False, "rewarded": False, "rewards": []})
        self.backend.report = rejected
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            app._confirm_and_send()
        self._pump(lambda: app.phase == "result" and not app.busy)
        self.assertTrue(app._report_invalidates_session())
        self.assertIn("token 已失效（HTTP 401/403）", app.status_title.cget("text"))
        self.assertIn("不能继续复用", app.status_detail.cget("text"))
        texts = widget_texts(app.body)
        self.assertIn("已失效：清除会话并返回开始", texts)
        self.assertNotIn("继续用当前会话测试", texts)
        self.assertIn("保存脱敏诊断…", texts)
        # The GUI does not silently discard the bytes; retry is blocked until explicit clear.
        app._return_to_preview()
        self.assertEqual(app.phase, "result")
        self.assertEqual(app.token, TOKEN)
        self.assertEqual(len(self.backend.redeem_calls), 1)
        app._reset_to_start()
        self.assertEqual(app.phase, "start")
        self.assertIsNone(app.token)
        self.assertEqual(app.session_runs, 0)
        self.assertFalse(app.token_close_hint_visible)

    def test_only_server_rejected_token_status_marks_session_invalid(self) -> None:
        app = self.app
        for status, expected in ((401, True), (403, True), (429, False), (422, False), (404, False), (200, False), (None, False)):
            with self.subTest(status=status):
                report = {"activities": [{"status": 200, "rewarded": True}, {"status": status, "rewarded": False}]}
                self.assertEqual(app._report_invalidates_session(report), expected)
        self.assertFalse(app._report_invalidates_session({"activities": []}))
        self.assertFalse(app._report_invalidates_session(None))
        self.assertFalse(app._report_invalidates_session({"activities": [{"status": 200}, {"status": 401, "_placeholder": True}]}))
        self.assertTrue(app._report_invalidates_session({"activities": ["not-a-dict", {"status": 403}]}))

    def test_return_to_preview_requires_idle_session_and_keeps_state_otherwise(self) -> None:
        app = self.app
        app._start_capture()
        self._pump(lambda: app.phase == "preview" and not app.busy)
        first_report = sample_report()
        app.report = first_report
        app.phase = "result"
        app.busy = True
        app._return_to_preview()
        self.assertEqual(app.phase, "result")
        self.assertTrue(app.busy)
        app.busy = False
        original_token = app.token
        app.token = None
        app._return_to_preview()
        self.assertEqual(app.phase, "result")
        self.assertIsNone(app.token)
        app.token = original_token
        app._return_to_preview()
        self.assertEqual(app.phase, "preview")
        self.assertEqual(app.token, TOKEN)
        self.assertIs(app.report, first_report)
        self.assertEqual(app.session_runs, 0)


if __name__ == "__main__":
    unittest.main()
