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

from hd2bluecoin import gui, gui_model as gm
from hd2bluecoin.capture import CaptureError, CaptureEvent, CaptureResult

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/gui-flow"))
BLOCK = bytes((index * 13 + 5) & 255 for index in range(512))


def sample_report() -> dict:
    return {
        "ok": True, "host": "api.live.prod.thehelldiversgame.com",
        "path": "/api/Operation/Mission/ActivityV2", "method": "POST",
        "token_masked": "<session UUID, 36 chars, sha8=deadbeef>",
        "key_id": "t8w6", "ua_sha256": "ua-hash", "keyblock_bytes": 512,
        "activity_total": 3, "requests_sent": 3, "stopped_reason": None,
        "activities": [
            {
                "activity_id": activity_id, "status": 200, "hash_status": "SignatureValid",
                "accepted": True, "rewarded": True,
                "rewards": [{"mixId": 100 + index, "amount": 3}],
                "ct": 1700000000000000 + index, "x_signature": "sig-secret" + str(index),
                "request_payload": {"uniqueId": 99 + index}, "request_body_sha256": "r" * 64,
                "response_bytes": 99, "response_sha256": "s" * 64,
                "elapsed_seconds": 0.1, "network_error": None,
            }
            for index, activity_id in enumerate((2140130854, 170839374, 1967761220))
        ],
    }


class FakeBackend:
    def __init__(self) -> None:
        self.capture_calls: list[dict] = []
        self.redeem_calls: list[dict] = []
        self.preview_calls: list[str | None] = []
        self.block_until_cancel = False
        self.cancel_mode = False
        self.cleanup_results: list[object] = []
        self.report = sample_report()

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

    def redeem(self, **kwargs):
        self.redeem_calls.append(kwargs)
        return self.report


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
        self._stack.enter_context(mock.patch.object(gui, "redeem", side_effect=self.backend.redeem))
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
        self.assertEqual(self.backend.redeem_calls[0], {"token": TOKEN, "keyblock": BLOCK})
        self.assertEqual(app.report["requests_sent"], 3)
        self.assertIn("已完成", app.status_title.cget("text"))

        snapshot = app._diagnostics_snapshot()
        text = json.dumps(snapshot, ensure_ascii=False)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("sig-secret", text)
        self.assertNotIn("uniqueId", text)
        self.assertNotIn("192.168.1.5", text)
        self.assertEqual(snapshot["report"]["activities"][0]["rewards"], [{"mixId": 100, "amount": 3}])
        self.assertEqual(snapshot["capture"]["outcome"]["token_sha8"], app.token_sha8)

        app._reset_to_start()
        self.assertEqual(app.phase, "start")
        self.assertIsNone(app.token)
        self.assertIsNone(app.keyblock)
        self.assertIsNone(app.report)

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


if __name__ == "__main__":
    unittest.main()
