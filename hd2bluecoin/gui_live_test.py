"""Private, env-gated live self-test controller for the frozen GUI.

This is intentionally NOT a user feature.  It exists so a build can be driven
through the real Tk event loop, real capture/UAC helper, real preview and one
real redeem pass without external UI automation.  ``gui.main()`` enables it
only when ``HD2_BLUECOIN_GUI_LIVE_TEST_FILE`` is set; normal launches never
import or schedule this module.

Protocol with the external test runner:
  * status JSON is atomically replaced on each stage (no token/signature);
  * when armed, the controller writes ``armed_waiting_for_game_closed`` and
    waits for the gate file (default: status path + ".go"); the external
    runner closes the running game, then creates the gate;
  * the controller invokes the same handlers as the buttons, auto-answers the
    confirmation dialog with yes (the modal dialog itself is not shown),
    records the sanitized report, calls the same "完成" reset path and checks
    that token/keyblock/report are gone before destroying the window.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from . import __version__, gui_model as gm
from .client import (
    DEFAULT_PASS_INTERVAL_SECONDS, DEFAULT_REWARD_MIX_ID, activity_for_reward_mix,
)


class LiveTestController:
    """Drives BlueCoinApp via Tk ``after`` callbacks for live build verification."""

    def __init__(self, app, root, status_path: Path) -> None:
        self.app = app
        self.root = root
        self.status_path = Path(status_path)
        gate_env = os.environ.get("HD2_BLUECOIN_GUI_LIVE_GATE_FILE")
        self.gate_path = Path(gate_env) if gate_env else self.status_path.with_name(self.status_path.name + ".go")
        self.timeout = float(os.environ.get("HD2_BLUECOIN_GUI_LIVE_TIMEOUT", "420"))
        self.live_passes, self.live_pass_interval = gm.parse_send_plan(
            os.environ.get("HD2_BLUECOIN_GUI_LIVE_PASSES", "1"),
            os.environ.get(
                "HD2_BLUECOIN_GUI_LIVE_PASS_INTERVAL", f"{DEFAULT_PASS_INTERVAL_SECONDS:g}"
            ),
        )
        self.live_mix_id = int(os.environ.get("HD2_BLUECOIN_GUI_LIVE_MIX_ID", str(DEFAULT_REWARD_MIX_ID)))
        self.live_activity_id = activity_for_reward_mix(self.live_mix_id)
        self.started_at = time.monotonic()
        self.started = False
        self.armed_notified = False
        self.opened_game = False
        self.preview_done = False
        self.confirm_requested = False
        self.reset_done = False
        self.finished = False
        self.success = False
        self.warnings: list[str] = []
        self.capture_outcome: dict | None = None
        self.preview_info: dict | None = None
        self.report_summary: dict | None = None
        self.token_sha8: str | None = None
        self._gui_module = None
        self._orig_showwarning = None
        self._patch_messagebox()
        self._write("initializing", phase=self.app.phase)

    # -------------------------------------------------------------- plumbing
    def _patch_messagebox(self) -> None:
        from . import gui as gui_module
        self._gui_module = gui_module
        self._orig_showwarning = gui_module.messagebox.showwarning

        def nonblocking_showwarning(*args, **kwargs):
            self.warnings.append(" ".join(str(arg) for arg in args)[-300:])
            return "ok"

        gui_module.messagebox.showwarning = nonblocking_showwarning

    def _restore_messagebox(self) -> None:
        try:
            if self._gui_module is not None and self._orig_showwarning is not None:
                self._gui_module.messagebox.showwarning = self._orig_showwarning
                self._orig_showwarning = None
        except Exception:
            pass

    def _write(self, stage: str, **fields: Any) -> None:
        data: dict[str, Any] = {
            "stage": stage,
            "app_version": __version__,
            "phase": self.app.phase,
            "elapsed_seconds": round(time.monotonic() - self.started_at, 2),
        }
        data.update(fields)
        tmp = self.status_path.with_name(self.status_path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.status_path)

    def _reschedule(self) -> None:
        if not self.finished:
            self.root.after(150, self.tick)

    def _finish(self, stage: str, ok: bool, **fields: Any) -> None:
        if self.finished:
            return
        self.finished = True
        self.success = ok
        try:
            self._write(stage, ok=ok, **fields)
        finally:
            self._restore_messagebox()
            try:
                self.app._destroy_window()
            except Exception:
                pass

    def _fail(self, reason: str, **fields: Any) -> None:
        try:
            self._finish(
                "failed", False, reason=reason, phase=self.app.phase,
                warnings=self.warnings, report=self.report_summary,
                **fields,
            )
        except Exception:
            pass

    # --------------------------------------------------------------- tick loop
    def tick(self) -> None:
        if self.finished:
            return
        app = self.app
        try:
            if time.monotonic() - self.started_at > self.timeout:
                self._fail("GUI live selftest timed out")
                return
            if not self.started:
                if app.phase == "start" and not app.busy:
                    if not app.system_status.can_capture:
                        self._fail("pre-start system status is not ready", status=app.system_status.headline)
                        return
                    self.started = True
                    self._write("starting_capture", phase=app.phase)
                    app._start_capture()
                self._reschedule()
                return
            if app.phase in ("capture_error", "plan_error", "cleanup_error", "send_error"):
                capture_error = app.capture_error.to_dict() if app.capture_error is not None else None
                cleanup_error = app.cleanup_error.to_dict() if app.cleanup_error is not None else None
                self._fail(
                    "app entered an error phase", error_view=app.error_view,
                    capture_error=capture_error, cleanup_error=cleanup_error,
                )
                return
            if app.phase == "armed" and not self.opened_game:
                if not self.armed_notified:
                    self.armed_notified = True
                    self._write("armed_waiting_for_game_closed", phase=app.phase)
                if self.gate_path.exists():
                    try:
                        self.gate_path.unlink()
                    except OSError:
                        pass
                    self.opened_game = True
                    self._write("open_game_requested", phase=app.phase)
                    app._on_open_game()
                    if self.warnings:
                        self._fail("open game produced a warning", warnings=self.warnings)
                        return
                self._reschedule()
                return
            if app.phase == "preview" and not self.preview_done:
                self.preview_done = True
                self.token_sha8 = app.token_sha8
                self.capture_outcome = app.capture_outcome
                self.preview_info = {
                    "token_sha8": app.token_sha8,
                    "keyblock_bytes": len(app.keyblock or b""),
                    "reward_mix_id": self.live_mix_id,
                    "activity_id": self.live_activity_id,
                    "passes_requested": self.live_passes,
                    "pass_interval_seconds": self.live_pass_interval,
                }
                from . import gui as gui_module_labels
                app.reward_choice_var.set(gui_module_labels.REWARD_LABELS[self.live_mix_id])
                app.passes_var.set(str(self.live_passes))
                app.pass_interval_var.set(f"{self.live_pass_interval:g}")
                self._write(
                    "preview_ready", token_sha8=self.token_sha8,
                    capture_outcome=self.capture_outcome, keyblock_bytes=len(app.keyblock or b""),
                )
                # Auto-answer only the explicit confirmation dialog; all other
                # dialog calls keep their normal behavior (showwarning is
                # non-blocking above so a launch failure cannot hang the test).
                original_ask = self._gui_module.messagebox.askyesno
                self._gui_module.messagebox.askyesno = lambda *args, **kwargs: True
                try:
                    app._confirm_and_send()
                finally:
                    self._gui_module.messagebox.askyesno = original_ask
                self.confirm_requested = True
                self._write("confirm_auto_answered_yes", phase=app.phase)
                self._reschedule()
                return
            if app.phase == "result" and self.confirm_requested and not self.reset_done:
                self.reset_done = True
                self.report_summary = gm.sanitize_report(app.report, token=app.token)
                self._write("result_ready", report=self.report_summary)
                app._reset_to_start()
                self._write("reset_requested", phase=app.phase)
                self._reschedule()
                return
            if self.reset_done and app.phase == "start" and not app.busy:
                token_cleared = (
                    app.token is None and app.token_sha8 is None
                    and app.keyblock is None and app.report is None
                )
                self._finish(
                    "done", True, token_cleared=token_cleared,
                    token_sha8=self.token_sha8, capture_outcome=self.capture_outcome,
                    preview=self.preview_info, report=self.report_summary,
                    warnings=self.warnings, system_level_after_reset=app.system_status.level,
                )
                return
            self._reschedule()
        except Exception as exc:  # never leave the Tk mainloop stuck without a tick
            self._fail(f"unexpected {type(exc).__name__}: {exc}")
