"""Thin Tkinter/ttk single-window GUI for hd2-bluecoin-case.

The GUI is a coordinator over the existing CLI core.  Session acquisition is
the one-time setup (capture with progress + cooperative cancel).  The test
workbench (preview -> explicit confirmation -> sending -> results) is a loop:
one in-memory token/keyblock can run several planned tests with different
rewards/modes until the user ends the session or the server invalidates the
token.  The token is never displayed or logged; it is written to disk only
when the user explicitly opts into the per-user Windows DPAPI local vault.
"""

from __future__ import annotations

import math
import os
import queue
import threading
import time
from typing import Callable
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, gui_model as gm
from .capture import (
    CaptureError, CaptureEvent, CaptureResult, capture_session,
    cleanup_stale_capture, token_sha8,
)
from .client import (
    DEFAULT_DELAY_SECONDS, DEFAULT_PASS_INTERVAL_SECONDS, DEFAULT_REWARD_MIX_ID,
    DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS, DEFAULT_MAX_RATE_LIMIT_RETRIES,
    DEFAULT_BATCH_SIZE, DEFAULT_BATCH_COUNT, DEFAULT_BATCH_COOLDOWN_SECONDS,
    LEGACY_KEY_ID, LEGACY_UA, MAX_PASSES, MAX_BATCH_SIZE, MEDALS_AVAILABLE_MIX_ID,
    REQUISITION_MIX_ID, SUPER_CREDITS_MIX_ID, activity_for_reward_mix, redeem_passes,
    probe_token, validate_run_inputs,
)
from . import token_store

CAPTURE_TIMEOUT = 180.0
REQUEST_TIMEOUT = 20.0
FONT = "Microsoft YaHei UI"
MONO = "Consolas"

COLORS = {
    "bg": "#f3f4f6",
    "card": "#ffffff",
    "text": "#111827",
    "muted": "#4b5563",
    "accent": "#b45309",
    "accent_hover": "#92400e",
    "success": "#166534",
    "warning": "#b45309",
    "danger": "#b91c1c",
    "border": "#d1d5db",
}
STEPS = ("1  获取会话", "2  预演设置", "3  发送 / 结果")
STEP_SEPARATORS = ("  →  ", "  ⇄  ")
REWARD_OPTIONS = (
    (SUPER_CREDITS_MIX_ID, "超级货币 Super Credits · mixId 2254107389 · 活动 2140130854"),
    (MEDALS_AVAILABLE_MIX_ID, "奖章 Medals · mixId 1276729503 · 活动 170839374"),
    (REQUISITION_MIX_ID, "申购点 Requisition · mixId 3608481516 · 活动 1967761220"),
)
REWARD_LABELS: dict[int, str] = dict(REWARD_OPTIONS)
DEFAULT_REWARD_LABEL = REWARD_LABELS[DEFAULT_REWARD_MIX_ID]
SEND_MODE_OPTIONS = (
    ("steady", "稳妥间隔：每轮一条，按轮间冷却"),
    ("burst", "短间隔连发后长等待：小批快发 + 长冷却"),
)
DEFAULT_SEND_MODE = "steady"
TOKEN_CAPTURED_CLOSE_HINT = "token已获取，现在可以关闭游戏，但是重新登录需要重新获取token"


def reward_mix_from_label(label: str) -> int:
    """Resolve a GUI reward selection label to its mixId; reject unknown text."""
    for mix_id, text in REWARD_OPTIONS:
        if label == text:
            return mix_id
    raise ValueError("请选择一种奖励类型（mixId）。")


CAPTURE_STAGE_TEXT = {
    "preparing": "检查系统状态与上次遗留的抓取记录…",
    "stale_cleanup": "先恢复上次遗留的 hosts / 临时证书…",
    "resolving": "解析游戏 API 的真实地址与本机路由…",
    "certificates": "生成本次临时 CA、服务器证书与 CRL…",
    "starting": "管理员授权完成，正在启动本地 CRL 与 TLS 中继…",
    "arming": "正在请求管理员授权（UAC）——按需添加最小防火墙放行（仅便携版当前程序、入站 TCP 443），并临时设置 hosts 与本机 CA。请在弹窗选择“是”；如果没看到弹窗，请检查任务栏。",
}


def _tri(value: bool | None) -> str:
    if value is True:
        return "是"
    if value is False:
        return "否"
    return "未确认"


class BlueCoinApp:
    """Owns the Tk widgets and worker coordination.  All Tk calls stay on the main thread."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self._destroying = False
        self.op_seq = 0
        self.active_op: int | None = None
        self.active_kind: str | None = None
        self.busy = False
        self.close_requested = False
        self.phase = "start"
        self.system_status = gm.inspect_system_status()
        self.system_unclean = self.system_status.needs_cleanup
        self.info_message: str | None = None
        self.error_view: tuple[str, str] | None = None
        self.capture_stage_text = CAPTURE_STAGE_TEXT["preparing"]
        self.capture_stage_phase = "preparing"
        self.token_close_hint_visible = False
        self.capture_outcome: dict | None = None
        self.capture_error: CaptureError | None = None
        self.cleanup_error: CaptureError | None = None
        self.preview_error: BaseException | None = None
        self.send_error: BaseException | None = None
        self.token: str | None = None
        self.token_sha8: str | None = None
        self.keyblock: bytes | None = None
        self.exe_path: str | None = None
        self.report: dict | None = None
        self.session_runs = 0
        self.passes_var = tk.StringVar(master=root, value="1")
        self.pass_interval_var = tk.StringVar(
            master=root, value=f"{DEFAULT_PASS_INTERVAL_SECONDS:g}"
        )
        self.reward_choice_var = tk.StringVar(master=root, value=DEFAULT_REWARD_LABEL)
        self.send_mode_var = tk.StringVar(master=root, value=SEND_MODE_OPTIONS[0][1])
        self.batch_size_var = tk.StringVar(master=root, value=str(DEFAULT_BATCH_SIZE))
        self.batch_count_var = tk.StringVar(master=root, value=str(DEFAULT_BATCH_COUNT))
        self.batch_cooldown_var = tk.StringVar(master=root, value=f"{DEFAULT_BATCH_COOLDOWN_SECONDS:g}")
        self.total_rounds_var = tk.StringVar(master=root, value="")
        self.batch_size_var.trace_add("write", self._refresh_round_total)
        self.batch_count_var.trace_add("write", self._refresh_round_total)
        self.send_mode_var.trace_add("write", self._refresh_mode_controls)
        self.save_token_var = tk.BooleanVar(master=root, value=False)
        self.send_mode: str = DEFAULT_SEND_MODE
        self.send_batch_size: int | None = None
        self.send_batch_cooldown: float | None = None
        self.vault_saved_for_session = False
        self.send_live_title: str = ""
        self.send_live_detail: str = ""
        self.send_passes_requested: int | None = None
        self.send_reward_mix_id: int | None = None
        self.send_cancel_event: threading.Event | None = None
        self.events: list[CaptureEvent] = []
        self.diag_lines: list[str] = []
        self.cancel_event: threading.Event | None = None
        self.countdown_deadline: float | None = None
        self.armed_game_requested = False
        self.diag_visible = False
        self._body_refs: dict[str, tk.Widget] = {}
        self._content_parent: tk.Misc | None = None
        self._preview_canvas: tk.Canvas | None = None
        self._poll_after_id: str | None = None
        self._setup_style()
        self._build_layout()
        self._render()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_after_id = self.root.after(100, self._poll_queue)

    # ------------------------------------------------------------------ layout
    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Primary.TButton", font=(FONT, 11, "bold"), padding=(18, 10),
            foreground="#ffffff", background=COLORS["accent"], bordercolor=COLORS["accent"],
            focusthickness=0,
        )
        style.map(
            "Primary.TButton",
            background=[("active", COLORS["accent_hover"]), ("disabled", "#d1d5db")],
            foreground=[("disabled", "#6b7280")],
        )
        style.configure(
            "Secondary.TButton", font=(FONT, 10), padding=(12, 7),
            background="#e5e7eb", foreground=COLORS["text"], bordercolor=COLORS["border"],
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#d1d5db"), ("disabled", "#f3f4f6")],
            foreground=[("disabled", "#9ca3af")],
        )
        style.configure(
            "Quiet.TButton", font=(FONT, 9), padding=(8, 4),
            background=COLORS["bg"], foreground=COLORS["muted"], bordercolor=COLORS["bg"],
        )
        style.map(
            "Quiet.TButton",
            background=[("active", "#e5e7eb")], foreground=[("active", COLORS["text"])],
        )
        style.configure(
            "Cleanup.TButton", font=(FONT, 10), padding=(12, 7),
            background="#fff7ed", foreground="#9a3412", bordercolor="#fdba74",
        )
        style.map(
            "Cleanup.TButton",
            background=[("active", "#ffedd5"), ("disabled", "#f3f4f6")],
            foreground=[("disabled", "#9ca3af")],
        )
        style.configure(
            "Results.Treeview", font=(FONT, 9), rowheight=30,
            background=COLORS["card"], fieldbackground=COLORS["card"], foreground=COLORS["text"],
            borderwidth=0,
        )
        style.configure(
            "Results.Treeview.Heading", font=(FONT, 9, "bold"),
            background="#e5e7eb", foreground=COLORS["text"], relief="flat",
        )
        style.map(
            "Results.Treeview",
            background=[("selected", COLORS["card"])], foreground=[("selected", COLORS["text"])],
        )
        style.configure(
            "Horizontal.TProgressbar", troughcolor="#e5e7eb", background=COLORS["accent"],
            bordercolor="#e5e7eb", lightcolor=COLORS["accent"], darkcolor=COLORS["accent"],
        )

    def _build_layout(self) -> None:
        self.root.title("HD2 BlueCoin Case")
        self.root.configure(bg=COLORS["bg"])
        self.root.geometry("960x830")
        self.root.minsize(880, 700)
        outer = tk.Frame(self.root, bg=COLORS["bg"])
        outer.pack(fill="both", expand=True, padx=24, pady=18)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(3, weight=1)
        header = tk.Frame(outer, bg=COLORS["bg"])
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(
            header, text="HD2 BlueCoin Case", font=(FONT, 21, "bold"),
            fg=COLORS["text"], bg=COLORS["bg"],
        ).pack(anchor="w")
        tk.Label(
            header, text=f"免费开源 · 仅限你自己的测试账号 · v{__version__}", font=(FONT, 9),
            fg=COLORS["muted"], bg=COLORS["bg"],
        ).pack(anchor="w", pady=(2, 0))
        steps = tk.Frame(outer, bg=COLORS["bg"])
        steps.grid(row=1, column=0, sticky="ew", pady=(14, 10))
        self.step_labels: list[tk.Label] = []
        for index, step_text in enumerate(STEPS):
            label = tk.Label(steps, text=step_text, font=(FONT, 10), fg=COLORS["muted"], bg=COLORS["bg"])
            label.pack(side="left")
            self.step_labels.append(label)
            if index < len(STEPS) - 1:
                tk.Label(steps, text=STEP_SEPARATORS[index], font=(FONT, 10), fg="#9ca3af", bg=COLORS["bg"]).pack(side="left")
        tk.Label(
            steps, text="  同一会话可返回预演反复测试", font=(FONT, 9),
            fg=COLORS["muted"], bg=COLORS["bg"],
        ).pack(side="left")
        card = tk.Frame(
            outer, bg=COLORS["card"], highlightbackground=COLORS["border"], highlightthickness=1,
        )
        card.grid(row=2, column=0, sticky="ew")
        inner = tk.Frame(card, bg=COLORS["card"])
        inner.pack(fill="x", padx=18, pady=14)
        self.status_title = tk.Label(
            inner, text="", font=(FONT, 13, "bold"), fg=COLORS["text"], bg=COLORS["card"],
            anchor="w", justify="left", wraplength=840,
        )
        self.status_title.pack(fill="x", anchor="w")
        self.status_detail = tk.Label(
            inner, text="", font=(FONT, 10), fg=COLORS["muted"], bg=COLORS["card"],
            anchor="w", justify="left", wraplength=840,
        )
        self.status_detail.pack(fill="x", anchor="w", pady=(5, 0))
        self.token_close_hint = tk.Label(
            inner, text="", font=(FONT, 11, "bold"), fg=COLORS["success"],
            bg=COLORS["card"], anchor="w", justify="left", wraplength=840,
        )
        self.body = tk.Frame(outer, bg=COLORS["bg"])
        self.body.grid(row=3, column=0, sticky="nsew", pady=(14, 8))
        self.progress = ttk.Progressbar(outer, mode="indeterminate")
        self.progress.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        self.progress.grid_remove()
        self.diag_frame = tk.Frame(outer, bg="#111827")
        self.diag_frame.grid(row=5, column=0, sticky="ew", pady=(0, 8))
        diag_text = tk.Text(
            self.diag_frame, height=10, bg="#111827", fg="#e5e7eb", insertbackground="#e5e7eb",
            relief="flat", wrap="word", font=(MONO, 9), padx=10, pady=8,
        )
        diag_scroll = ttk.Scrollbar(self.diag_frame, orient="vertical", command=diag_text.yview)
        diag_text.configure(yscrollcommand=diag_scroll.set)
        diag_text.pack(side="left", fill="both", expand=True)
        diag_scroll.pack(side="right", fill="y")
        diag_text.insert("1.0", "诊断信息会显示在这里；不会包含会话 token、签名或请求正文。")
        diag_text.configure(state="disabled")
        self.diag_text = diag_text
        self.diag_frame.grid_remove()
        footer = tk.Frame(outer, bg=COLORS["bg"])
        footer.grid(row=6, column=0, sticky="ew", pady=(4, 0))
        self.cleanup_btn = ttk.Button(
            footer, text="清理残留", style="Cleanup.TButton", command=self._on_cleanup_button,
        )
        self.cleanup_btn.pack(side="left")
        self.diag_btn = ttk.Button(
            footer, text="显示诊断 ▾", style="Quiet.TButton", command=self._toggle_diag,
        )
        self.diag_btn.pack(side="left", padx=(8, 0))
        self.save_diag_btn = ttk.Button(
            footer, text="保存脱敏诊断…", style="Quiet.TButton", command=self._save_diagnostics,
        )
        self.save_diag_btn.pack(side="right")

    # ------------------------------------------------------------- rendering
    def _mk_label(self, parent: tk.Misc, text: str, *, size: int = 10, bold: bool = False,
                  fg: str | None = None, bg: str | None = None, wraplength: int = 880) -> tk.Label:
        return tk.Label(
            parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
            fg=fg or COLORS["text"], bg=bg or COLORS["bg"], anchor="w", justify="left",
            wraplength=wraplength,
        )

    def _add(self, text: str, *, size: int = 10, bold: bool = False, fg: str | None = None,
             bg: str | None = None, pady: tuple[int, int] = (0, 8), parent: tk.Misc | None = None,
             wraplength: int = 880) -> tk.Label:
        label = self._mk_label(parent or self._content_parent or self.body, text, size=size, bold=bold, fg=fg, bg=bg,
                               wraplength=wraplength)
        label.pack(fill="x", anchor="w", pady=pady)
        return label

    def _card(self, parent: tk.Misc | None = None) -> tuple[tk.Frame, tk.Frame]:
        card = tk.Frame(
            parent or self._content_parent or self.body, bg=COLORS["card"],
            highlightbackground=COLORS["border"], highlightthickness=1,
        )
        inner = tk.Frame(card, bg=COLORS["card"])
        inner.pack(fill="x", padx=16, pady=12)
        return card, inner

    def _button_row(self) -> tk.Frame:
        row = tk.Frame(self.body, bg=COLORS["bg"])
        row.pack(fill="x", pady=(0, 8))
        return row

    def _primary(self, parent: tk.Misc, text: str, command: Callable[[], None], *, state: str = "normal") -> ttk.Button:
        button = ttk.Button(
            parent, text=text, style="Primary.TButton", command=command, state=state,
            cursor="hand2" if state == "normal" else "",
        )
        button.pack(side="left")
        return button

    def _secondary(self, parent: tk.Misc, text: str, command: Callable[[], None], *,
                   left: int = 0, state: str = "normal") -> ttk.Button:
        button = ttk.Button(
            parent, text=text, style="Secondary.TButton", command=command, state=state,
            cursor="hand2" if state == "normal" else "",
        )
        button.pack(side="left", padx=(left, 0))
        return button

    def _set_status(self, title: str, detail: str, color: str) -> None:
        self.status_title.configure(text=title, fg=color)
        self.status_detail.configure(text=detail)

    def _set_token_close_hint(self, visible: bool) -> None:
        """Keep the close-game / re-login warning visible until the token is cleared."""
        self.token_close_hint_visible = bool(visible)
        if visible:
            self.token_close_hint.configure(text=TOKEN_CAPTURED_CLOSE_HINT)
            if not self.token_close_hint.winfo_manager():
                self.token_close_hint.pack(fill="x", anchor="w", pady=(8, 0))
        else:
            self.token_close_hint.configure(text="")
            if self.token_close_hint.winfo_manager():
                self.token_close_hint.pack_forget()

    def _report_invalidates_session(self, report: dict | None = None) -> bool:
        """Return True only when the server explicitly rejected the token."""
        report = report if report is not None else self.report
        if not isinstance(report, dict):
            return False
        items = [item for item in (report.get("activities") or []) if isinstance(item, dict) and not item.get("_placeholder")]
        if not items:
            return False
        last = items[-1]
        return last.get("status") in (401, 403)

    def _render_status(self) -> None:
        phase = self.phase
        if phase == "start":
            st = self.system_status
            detail = st.detail
            if self.info_message:
                detail = self.info_message + "\n" + detail
            color = COLORS[{"ready": "success", "needs_cleanup": "warning", "blocked": "danger"}[st.level]]
            self._set_status(st.headline, detail, color)
        elif phase == "capturing":
            self._set_status("正在准备本地抓取…", self.capture_stage_text, COLORS["accent"])
        elif phase == "armed":
            self._set_status(
                "已就绪：请现在启动游戏并登录测试账号",
                "已临时映射 hosts 并信任本次 CA。请让游戏建立一条新连接，等待本工具自动取得会话。",
                COLORS["accent"],
            )
        elif phase == "previewing":
            self._set_status(
                "抓取成功，系统已恢复",
                "hosts 已还原、临时 CA 已移除、本地中继已停止。正在读取本机签名材料并准备预演…",
                COLORS["success"],
            )
        elif phase == "preview":
            if self.session_runs:
                self._set_status(
                    f"同一会话可继续测试（已发起 {self.session_runs} 次，当前计划尚未发送）",
                    "token 仍只保留在本次进程内存中，不会因一次测试结束而失效。可修改奖励、轮数、模式或冷却后再次明确确认；不要重新登录，重新登录会使旧 token 失效并需重新抓取。只有点“结束并清除会话”才会丢弃内存会话。",
                    COLORS["success"],
                )
            else:
                self._set_status(
                    "预演已就绪（尚未发送任何请求）",
                    "hosts 已还原、临时 CA 已移除、本地中继已停止。请核对下方内容，再确认是否发送。",
                    COLORS["success"],
                )
        elif phase == "sending":
            passes = self.send_passes_requested or 1
            mix_id = self.send_reward_mix_id
            reward_note = f"每轮仅发送所选 mixId {mix_id} 对应的一条请求" if mix_id is not None else "每轮仅发送所选奖励的一条请求"
            if self.send_live_title:
                self._set_status(self.send_live_title, self.send_live_detail, COLORS["accent"])
            elif passes > 1:
                self._set_status(f"正在发送：计划 {passes} 轮 / {passes} 条…", f"{reward_note}；同一会话复用，按所选模式继续。HTTP429会冷却后有界重试，其他失败/空奖励立即停止；不并发。可点“停止后续轮次”。", COLORS["accent"])
            else:
                self._set_status("正在发送一次（仅 1 条）…", f"{reward_note}；其他失败不重试，不并发；HTTP429会冷却后有界重试。请等待结果，不要关闭窗口。", COLORS["accent"])
        elif phase == "result":
            report = self.report or {}
            sent = report.get("requests_sent", 0)
            total = report.get("activity_total", report.get("passes_requested", 1) or 1)
            requested = report.get("passes_requested", 1) or 1
            completed = report.get("passes_completed", 1 if report.get("ok") else 0) or 0
            succeeded = report.get("requests_succeeded")
            if succeeded is None:
                succeeded = sum(1 for item in (report.get("activities") or []) if isinstance(item, dict) and item.get("rewarded"))
            if report.get("cancelled"):
                self._set_status(
                    "已停止：后续轮次未发送",
                    f"完成 {completed}/{requested} 轮；实际HTTP尝试 {sent} 条（含429），成功 {succeeded} 条。逐项结果见下方。",
                    COLORS["warning"],
                )
            elif not report.get("ok") and report.get("rate_limit_exhausted"):
                self._set_status("已停止：429自动等待重试次数已用尽", f"完成 {completed}/{requested} 轮；实际HTTP尝试 {sent} 条（含429），其中成功 {report.get('requests_succeeded', 0)} 条；等待 {report.get('rate_limit_waits', 0)} 次后仍限流。逐项结果见下方。", COLORS["danger"])
            elif report.get("ok"):
                recovered = f"期间429共 {report.get('rate_limit_events', 0)} 次，等待重试 {report.get('rate_limit_waits', 0)} 次后恢复。" if report.get("rate_limited") else ""
                self._set_status(
                    "已完成：计划的所有轮次均被接受并返回奖励" if requested > 1 else "已完成：所选奖励的请求已被接受并返回奖励",
                    f"完成 {completed}/{requested} 轮，实际HTTP尝试 {sent} 条（含429），成功 {succeeded} 条。{recovered}逐项结果见下方。",
                    COLORS["success"],
                )
            elif self._report_invalidates_session(report):
                self._set_status(
                    "已停止：当前会话 token 已失效（HTTP 401/403）",
                    f"完成 {completed}/{requested} 轮；实际HTTP尝试 {sent} 条（含429），成功 {succeeded} 条。该 token 已不能继续复用；请清除会话并重新抓取（通常需要重新登录以取得新会话）。",
                    COLORS["danger"],
                )
            else:
                recovered = f"期间HTTP429共 {report.get('rate_limit_events', 0)} 次，完成自动等待重试 {report.get('rate_limit_waits', 0)} 次。" if report.get("rate_limited") else ""
                self._set_status(
                    "已停止：没有继续发送剩余请求",
                    f"完成 {completed}/{requested} 轮；实际HTTP尝试 {sent} 条（含429），成功 {succeeded} 条。{recovered}原因与后续动作见下方。",
                    COLORS["warning"],
                )
        elif phase == "cleanup":
            self._set_status(
                "正在清理残留…",
                "按顺序验证并还原 hosts、移除临时 CA、停止本地服务。若出现 UAC，请选择“是”。",
                COLORS["accent"],
            )
        elif phase in ("capture_error", "plan_error", "cleanup_error", "send_error"):
            title, detail = self.error_view or ("操作未完成", "请查看诊断信息后重试。")
            if phase == "capture_error":
                color = COLORS["danger"] if (self.capture_error and self.capture_error.cleanup_complete is not True) else COLORS["warning"]
            elif phase == "cleanup_error":
                color = COLORS["danger"]
            else:
                color = COLORS["warning"]
            self._set_status(title, detail, color)
        else:
            self._set_status("操作未完成", "请查看诊断信息后重试。", COLORS["warning"])

    def _step_index(self) -> int:
        if self.phase in ("previewing", "preview", "plan_error"):
            return 1
        if self.phase in ("sending", "result", "send_error"):
            return 2
        return 0

    def _render_steps(self) -> None:
        current = self._step_index()
        for index, label in enumerate(self.step_labels):
            if index == current:
                label.configure(fg=COLORS["accent"], font=(FONT, 10, "bold"))
            elif index < current:
                label.configure(fg=COLORS["success"], font=(FONT, 10, "normal"))
            else:
                label.configure(fg=COLORS["muted"], font=(FONT, 10, "normal"))

    def _render(self) -> None:
        if self._destroying:
            return
        self._render_status()
        self._content_parent = None
        self._preview_canvas = None
        for child in self.body.winfo_children():
            child.destroy()
        self._body_refs = {}
        self._render_steps()
        builder = getattr(self, f"_build_{self.phase}", None)
        if builder is None:
            builder = self._build_fallback
        try:
            builder()
        finally:
            self._content_parent = None
        self._sync_chrome()

    def _sync_chrome(self) -> None:
        if self.busy:
            if not self.progress.winfo_manager():
                self.progress.grid()
            self.progress.start(12)
        else:
            self.progress.stop()
            if self.progress.winfo_manager():
                self.progress.grid_remove()
        self.cleanup_btn.configure(state="disabled" if self.busy else "normal")

    def _build_fallback(self) -> None:
        self._add("当前界面状态未知。请查看诊断信息，或点击“清理残留”。", size=11)
        row = self._button_row()
        self._primary(row, "返回开始", self._reset_to_start)

    # --------------------------------------------------------------- body views
    def _build_start(self) -> None:
        st = self.system_status
        meta = token_store.vault_metadata()
        row = self._button_row()
        if st.needs_cleanup:
            self._primary(row, "清理残留", self._start_cleanup)
            self._secondary(row, "重新检查状态", self._recheck_and_render, left=10)
        elif not st.can_capture:
            self._primary(row, "重新检查状态", self._recheck_and_render)
        else:
            self._primary(row, "开始抓取会话", self._start_capture, state=("disabled" if self.busy else "normal"))
            if meta.get("exists"):
                self._body_refs["reuse_saved_token_btn"] = self._secondary(row, "复用已保存 token（先探活）", self._reuse_saved_token, left=10, state=("disabled" if self.busy else "normal"))
        # Deleting the local vault is independent of capture readiness: offer it even when
        # the start page is asking for cleanup/recheck, while reuse still requires capture prerequisites.
        if meta.get("exists"):
            self._body_refs["delete_saved_token_btn"] = self._secondary(row, "删除已保存 token", self._delete_saved_token, left=10, state=("disabled" if self.busy else "normal"))
        self._add("流程：获取会话一次 → 测试工作台（预演设置 ⇄ 确认发送 / 结果）。同一有效 token 可反复调整奖励、轮数、模式并再次测试，无需每次重新抓取；结束会话、重新登录或 token 失效后才需重新获取。", size=12, bold=True, pady=(2, 10), wraplength=880)
        card, inner = self._card()
        card.pack(fill="x", pady=(0, 8))
        self._add("开始前", size=10, bold=True, fg=COLORS["accent"], bg=COLORS["card"],
                  parent=inner, pady=(0, 4))
        self._add(
            "• 请先完全退出游戏（如果它正在运行）。抓取就绪后需要重新启动并登录你的测试账号；已有的游戏连接不会切换到本地中继。",
            size=10, bg=COLORS["card"], parent=inner, pady=(0, 4),
        )
        self._add(
            "• 抓取借同一次 UAC 完成准备：便携版会为当前 exe 添加最小防火墙放行规则（仅入站 TCP 443，抓包结束后保留）；临时修改 hosts 并信任本次生成的一次性本地 CA。结束后先还原并验证 hosts，再移除 CA，最后停止中继。",
            size=10, bg=COLORS["card"], parent=inner, pady=(0, 4),
        )
        self._add("• 默认会话 token 只保存在进程内存，不写入磁盘；只有勾选“加密保存 token”才会写入当前 Windows 用户的 DPAPI 加密保险库，并可稍后探活复用。本步骤不会发送任何奖励请求。", size=10, bg=COLORS["card"], parent=inner, pady=(0, 0))
        tk.Checkbutton(self.body, text="抓取成功后加密保存 token 到本地（Windows DPAPI，当前用户；可在下次启动后探活复用）", variable=self.save_token_var, bg=COLORS["bg"], fg=COLORS["text"], activebackground=COLORS["bg"], anchor="w", justify="left", wraplength=860).pack(fill="x", pady=(0, 8))
        if meta.get("exists"):
            self._add("已保存 token：" + (f"sha8={meta.get('token_sha8')}，保存于 {meta.get('saved_utc')}。复用前会先发只读 GET 探活；失效需重新抓取，网络错误不会当成失效。" if meta.get('readable') else "文件存在但无法读取或格式不支持。"), size=9, fg=COLORS["muted"], pady=(0, 4))
        self._add(
            "仅限你自己的测试账号；使用可能违反游戏服务条款并带来账号风险。",
            size=9, fg=COLORS["muted"], pady=(4, 0),
        )

    def _build_capturing(self) -> None:
        row = self._button_row()
        cancel = ttk.Button(
            row, text="取消抓取并恢复网络", style="Secondary.TButton", command=self._cancel_capture,
        )
        cancel.pack(side="left")
        self._body_refs["cancel_btn"] = cancel
        self._add("如果 2 秒后没有出现 UAC 弹窗，请检查任务栏；弹出时请选择“是”。同一次 UAC 会准备最小防火墙规则，正常情况下不再另弹 Windows 防火墙询问。", size=10,
                  fg=COLORS["muted"], pady=(10, 4))
        self._add("取消会在安全节点生效：仍然先还原 hosts、再移除临时 CA、最后停止中继。", size=9,
                  fg=COLORS["muted"])

    def _build_armed(self) -> None:
        self._add("现在需要让游戏建立一条新连接", size=14, bold=True, pady=(4, 8))
        card, inner = self._card()
        card.pack(fill="x", pady=(0, 10))
        self._add("1. 如果游戏已经在运行，请先完全退出它。", size=10, bg=COLORS["card"],
                  parent=inner, pady=(0, 4))
        self._add("2. 点击下面“打开游戏（Steam）”，或从 Steam 重新启动《HELLDIVERS 2》。", size=10,
                  bg=COLORS["card"], parent=inner, pady=(0, 4))
        self._add("3. 登录你自己的测试账号，进入游戏/大厅并正常操作，等待本工具自动取得会话。", size=10,
                  bg=COLORS["card"], parent=inner, pady=(0, 0))
        row = self._button_row()
        self._primary(row, "打开游戏（Steam）", self._on_open_game)
        cancel = ttk.Button(
            row, text="取消抓取并恢复网络", style="Secondary.TButton", command=self._cancel_capture,
        )
        cancel.pack(side="left", padx=(10, 0))
        self._body_refs["cancel_btn"] = cancel
        if self.armed_game_requested:
            note_text = "已向 Steam 请求启动游戏。若没有反应，请从 Steam 手动启动。"
        else:
            note_text = "尚未请求 Steam 启动；也可以自行从 Steam 启动游戏。"
        self._body_refs["launch_note"] = self._add(note_text, size=9, fg=COLORS["muted"], pady=(0, 6))
        self._body_refs["countdown"] = self._add("", size=11, bold=True, fg=COLORS["accent"], pady=(0, 6))
        self._add("不要强制结束本程序。超时或取消后，工具会先还原 hosts，再移除临时 CA，最后停止中继。",
                  size=10, fg=COLORS["muted"])
        self._update_countdown()

    def _build_previewing(self) -> None:
        self._add("正在读取本机游戏签名材料并生成预演…", size=12, bold=True, pady=(8, 6))
        self._add("只读取你本机的 helldivers2.exe；这一步不联网，也不会发送任何请求。", size=10,
                  fg=COLORS["muted"])

    def _selected_send_mode_key(self) -> str:
        key = self.send_mode_var.get()
        for candidate, label in SEND_MODE_OPTIONS:
            if key == label:
                return candidate
        return key

    def _refresh_round_total(self, *_args) -> None:
        """Show burst's derived total rounds = batch size x batch count."""
        if not hasattr(self, "batch_size_spin") or self._selected_send_mode_key() != "burst":
            self.total_rounds_var.set("")
            return
        try:
            batch_size = int(self.batch_size_var.get().strip())
            batch_count = int(self.batch_count_var.get().strip())
        except (TypeError, ValueError):
            self.total_rounds_var.set("总轮数 = 每批条数 × 批次数 = —（请输入整数）")
            return
        total = batch_size * batch_count
        suffix = f"（超过 {MAX_PASSES} 轮上限）" if total > MAX_PASSES or batch_size < 1 or batch_count < 1 else ""
        self.total_rounds_var.set(f"总轮数 = 每批 {batch_size} 条 × {batch_count} 批 = {total} 轮{suffix}")

    def _refresh_mode_controls(self, *_args) -> None:
        """Enable only the parameters used by the selected send mode."""
        if not hasattr(self, "passes_spin"):
            self._refresh_round_total()
            return
        try:
            if not self.passes_spin.winfo_exists():
                return
        except tk.TclError:
            return
        burst = self._selected_send_mode_key() == "burst"
        for widget in (self.passes_spin, self.interval_spin):
            widget.configure(state="disabled" if burst else "normal")
        for widget in (self.batch_size_spin, self.batch_count_spin, self.batch_cooldown_spin):
            widget.configure(state="normal" if burst else "disabled")
        self._refresh_round_total()

    def _build_preview(self) -> None:
        # Primary actions stay pinned above the global footer. The tall plan/rules
        # content scrolls independently, so the send/end buttons never fall below
        # the visible body again when limits grow or the window is short.
        action_row = tk.Frame(self.body, bg=COLORS["bg"])
        action_row.pack(side="bottom", fill="x", pady=(8, 0))
        send_label = "确认再次发送（按上方设置）" if self.session_runs else "确认发送（按上方轮数）"
        self._body_refs["send_btn"] = self._primary(action_row, send_label, self._confirm_and_send)
        self._secondary(action_row, "结束并清除会话", self._request_end_session, left=10)

        scroll_host = tk.Frame(self.body, bg=COLORS["bg"])
        scroll_host.pack(side="top", fill="both", expand=True)
        scroll_host.rowconfigure(0, weight=1)
        scroll_host.columnconfigure(0, weight=1)
        canvas = tk.Canvas(
            scroll_host, bg=COLORS["bg"], highlightthickness=0, borderwidth=0,
            yscrollincrement=24,
        )
        scrollbar = ttk.Scrollbar(scroll_host, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        content = tk.Frame(canvas, bg=COLORS["bg"])
        content_id = canvas.create_window((0, 0), window=content, anchor="nw")
        self._preview_canvas = canvas
        self._content_parent = content

        def sync_scrollregion(_event: tk.Event | None = None) -> None:
            bbox = canvas.bbox("all")
            if bbox is not None:
                canvas.configure(scrollregion=bbox)

        def fit_width(event: tk.Event) -> None:
            canvas.itemconfigure(content_id, width=max(1, event.width))

        def scroll_with_wheel(event: tk.Event) -> str | None:
            delta = int(getattr(event, "delta", 0) or 0)
            if not delta:
                return None
            steps = int(-delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
            if steps:
                canvas.yview_scroll(steps, "units")
            return "break"

        content.bind("<Configure>", sync_scrollregion)
        canvas.bind("<Configure>", fit_width)
        canvas.bind("<MouseWheel>", scroll_with_wheel, add="+")

        def bind_wheel(widget: tk.Misc) -> None:
            widget.bind("<MouseWheel>", scroll_with_wheel, add="+")
            for child in widget.winfo_children():
                bind_wheel(child)

        self._add("同一会话的测试设置（可反复调整，无需重新抓取）", size=14, bold=True, pady=(2, 8))
        card, inner = self._card()
        card.pack(fill="x", pady=(0, 8))
        session_line = f"会话：已获取 · 长度 36 · sha8={self.token_sha8 or '—'}"
        if self.session_runs:
            session_line += f" · 本会话已发起 {self.session_runs} 次测试，token仍在内存中"
        self._add(session_line, size=10,
                  bg=COLORS["card"], parent=inner, pady=(0, 4))
        self._add("目标：POST https://api.live.prod.thehelldiversgame.com/api/Operation/Mission/ActivityV2",
                  size=10, bg=COLORS["card"], parent=inner, pady=(0, 4))
        self._add("签名材料：512 字节 · 已从本机游戏 exe 读取（内容不显示）", size=10,
                  bg=COLORS["card"], parent=inner, pady=(0, 0))
        self._add(
            "每轮只发送一种奖励：从下方下拉框选择一个 mixId；每轮只发 1 条签名 POST，不会同时发送另外两种活动。",
            size=11, bold=True, pady=(0, 4), wraplength=820,
        )
        plan_card, plan_inner = self._card()
        plan_card.pack(fill="x", pady=(0, 8))
        self._add("奖励类型（单选）", size=10, bold=True, fg=COLORS["accent"],
                  bg=COLORS["card"], parent=plan_inner, pady=(0, 3))
        self.reward_combo = ttk.Combobox(
            plan_inner, textvariable=self.reward_choice_var,
            values=[label for _mix_id, label in REWARD_OPTIONS], state="readonly",
            font=(FONT, 10), width=69,
        )
        self.reward_combo.pack(fill="x", pady=(0, 3))
        self._add(
            "奖章发奖由活动 170839374 一次完成：响应会同时列出 mixId 1276729503（可用余额）"
            "与 2398121714（累计总数）两项记账，但只发一次奖励；2398121714 不是第二种可选项。",
            size=9, fg=COLORS["muted"], bg=COLORS["card"], parent=plan_inner, pady=(0, 6), wraplength=820,
        )
        self._add("同一会话连续发送（可选）", size=10, bold=True, fg=COLORS["accent"], bg=COLORS["card"], parent=plan_inner, pady=(0, 3))
        mode_row = tk.Frame(plan_inner, bg=COLORS["card"]); mode_row.pack(fill="x", pady=(0, 3))
        tk.Label(mode_row, text="发送模式", font=(FONT, 10), fg=COLORS["text"], bg=COLORS["card"]).pack(side="left")
        self.mode_combo = ttk.Combobox(mode_row, textvariable=self.send_mode_var, values=[label for _key, label in SEND_MODE_OPTIONS], state="readonly", font=(FONT, 10), width=48); self.mode_combo.pack(side="left", padx=(6, 12))
        tk.Label(mode_row, text="只启用当前模式参数", font=(FONT, 9), fg=COLORS["muted"], bg=COLORS["card"]).pack(side="left")
        # Burst inputs: batch size x batch count -> total rounds is derived, never a base input.
        burst_row = tk.Frame(plan_inner, bg=COLORS["card"]); burst_row.pack(fill="x", pady=(0, 3))
        tk.Label(burst_row, text=f"每批条数（1–{MAX_BATCH_SIZE}）", font=(FONT, 10), fg=COLORS["text"], bg=COLORS["card"]).pack(side="left")
        self.batch_size_spin = tk.Spinbox(burst_row, from_=1, to=MAX_BATCH_SIZE, textvariable=self.batch_size_var, width=4, font=(FONT, 10)); self.batch_size_spin.pack(side="left", padx=(5, 10))
        tk.Label(burst_row, text=f"批次数（1–{MAX_PASSES}）", font=(FONT, 10), fg=COLORS["text"], bg=COLORS["card"]).pack(side="left")
        self.batch_count_spin = tk.Spinbox(burst_row, from_=1, to=MAX_PASSES, textvariable=self.batch_count_var, width=4, font=(FONT, 10)); self.batch_count_spin.pack(side="left", padx=(5, 10))
        tk.Label(burst_row, text="批后冷却 / 秒", font=(FONT, 10), fg=COLORS["text"], bg=COLORS["card"]).pack(side="left")
        self.batch_cooldown_spin = tk.Spinbox(burst_row, from_=0, to=300, textvariable=self.batch_cooldown_var, width=5, font=(FONT, 10)); self.batch_cooldown_spin.pack(side="left", padx=(5, 10))
        tk.Label(burst_row, textvariable=self.total_rounds_var, font=(FONT, 10, "bold"), fg=COLORS["accent"], bg=COLORS["card"]).pack(side="left")
        # Steady inputs: rounds and per-round interval only.
        plan_row = tk.Frame(plan_inner, bg=COLORS["card"]); plan_row.pack(fill="x", pady=(0, 3))
        tk.Label(plan_row, text=f"轮数（1–{MAX_PASSES}）", font=(FONT, 10), fg=COLORS["text"],
                 bg=COLORS["card"]).pack(side="left")
        self.passes_spin = tk.Spinbox(
            plan_row, from_=1, to=MAX_PASSES, textvariable=self.passes_var, width=5,
            font=(FONT, 10), justify="left", relief="solid", bd=1,
        )
        self.passes_spin.pack(side="left", padx=(6, 18))
        tk.Label(plan_row, text="轮间冷却 / 秒（0–300）", font=(FONT, 10), fg=COLORS["text"],
                 bg=COLORS["card"]).pack(side="left")
        self.interval_spin = tk.Spinbox(
            plan_row, from_=0, to=300, textvariable=self.pass_interval_var, width=6,
            font=(FONT, 10), justify="left", relief="solid", bd=1,
        )
        self.interval_spin.pack(side="left", padx=(6, 12))
        self._add(
            f"稳妥间隔（默认）：只设置轮数与轮间冷却（默认 {DEFAULT_PASS_INTERVAL_SECONDS:g}s），批量参数禁用。"
            f"短间隔连发后长等待：只设置每批条数、批次数与批后冷却；总轮数=每批条数×批次数（最多{MAX_PASSES}轮，每批最多{MAX_BATCH_SIZE}条），批内连续发、每满批后冷却（默认{DEFAULT_BATCH_SIZE}条/批、{DEFAULT_BATCH_COOLDOWN_SECONDS:g}s）。"
            "HTTP 429 不再立即终止：等待约65s后对未成功的那一轮做有界重试（默认最多3次），仍失败则停；其他失败/空奖励即停。"
            "复用本次会话，每轮/重试都重新生成随机字段并重新签名。",
            size=9, fg=COLORS["muted"], bg=COLORS["card"], parent=plan_inner, pady=(0, 0), wraplength=820,
        )
        rules = (
            "• 每轮只请求所选 mixId 对应的那一个活动（1 条）；只有 HTTP 200、HashStatus: SignatureValid 且 rewards 非空才算成功\n"
            "• 稳妥模式：轮数为n则发送n轮，轮间按冷却等待。连发模式：每批a条×共b批=总轮数a×b，无“轮数”输入、批内不等待、每个满批后且在下一批前等待；不足整批不会出现。\n"
            "• HTTP 429 为可恢复限流：等待冷却并对同一待完成轮有界重发，超过重试上限才停；其他非200/空奖励/网络失败即停\n"
            "• 每轮/每次429重试重新随机字段和签名；不并发、不发送 /Mission/end；奖励由服务器决定，只显示 mixId × amount\n"
            f"• 实测参考（单账号）：单批9条是失败边界，完整恢复约58–60s；默认选更保守的{DEFAULT_BATCH_SIZE}条/批、{DEFAULT_BATCH_COOLDOWN_SECONDS:g}s冷却"
        )
        rules_card, rules_inner = self._card()
        rules_card.pack(fill="x", pady=(0, 8))
        self._add(rules, size=10, bg=COLORS["card"], parent=rules_inner, pady=(0, 0))
        self._refresh_mode_controls()
        self._add(
            "每次新计划都会再次弹出确认；确认前不会联网。token 不会因一次测试成功、失败或429而消耗；只要没有重新登录，就可留在同一会话继续调整并测试。点“结束并清除会话”才会丢弃内存token与签名材料（已显式保存的加密保险库不会自动删除）。",
            size=9, fg=COLORS["muted"], pady=(2, 8), wraplength=880,
        )
        # Let the wheel scroll the preview while the pointer is over any non-interactive
        # label or card too; returning "break" also avoids accidental Spinbox edits.
        bind_wheel(content)
        sync_scrollregion()

    def _build_sending(self) -> None:
        passes = self.send_passes_requested or 1
        mix_id = self.send_reward_mix_id
        label = REWARD_LABELS.get(mix_id, "所选奖励") if mix_id is not None else "所选奖励"
        if passes > 1:
            self._add(
                f"正在连续发送，最多 {passes} 轮（{passes} 条；每轮只发 mixId {mix_id} 对应的一条）…",
                size=13, bold=True, pady=(8, 6), wraplength=820,
            )
            self._add(f"本轮所选：{label}", size=10, fg=COLORS["accent"], wraplength=820)
            self._add("同一 token 复用；每轮只发一条请求，成功后按所选模式冷却再继续。遇到 HTTP 429 会冷却后有界重试；其他失败或空奖励即停。",
                      size=10, fg=COLORS["muted"], pady=(0, 4))
            self._add("每轮请求都会重新生成随机字段并重新签名；只保留响应中的 mixId 与 amount。",
                      size=10, fg=COLORS["muted"])
        else:
            self._add("正在发送所选奖励，最多 1 条请求…", size=13, bold=True, pady=(8, 6), wraplength=820)
            self._add(f"本次所选：{label}", size=10, fg=COLORS["accent"], wraplength=820)
            self._add("不会同时发送另外两个活动。请求重新生成随机字段并重新签名；只保留响应中的 mixId 与 amount。", size=10,
                      fg=COLORS["muted"], pady=(0, 4))
            self._add("单条超时约 20 秒。HTTP 429 会进入可取消的冷却等待并有界重试；其他失败即停。", size=10, fg=COLORS["muted"])
        row = self._button_row()
        stop = ttk.Button(
            row, text="停止后续轮次", style="Secondary.TButton", command=self._cancel_sending,
        )
        stop.pack(side="left")
        self._body_refs["stop_send_btn"] = stop
        self._add("冷却等待中停止会立即取消等待；请求进行中则等该条返回。停止后不再开始下一轮，也不再把剩余重试额度用于新的尝试。",
                  size=9, fg=COLORS["muted"], pady=(2, 0))

    def _build_result(self) -> None:
        report = self.report or {}
        requested = int(report.get("passes_requested", 1) or 1)
        completed = int(report.get("passes_completed", 1 if report.get("ok") else 0) or 0)
        sent = report.get("requests_sent", 0)
        succeeded = report.get("requests_succeeded")
        if succeeded is None:
            succeeded = sum(1 for item in (report.get("activities") or []) if isinstance(item, dict) and item.get("rewarded"))
        run_prefix = f"第 {self.session_runs} 次测试 · " if self.session_runs else ""
        if report.get("cancelled"):
            heading = f"已停止：完成 {completed}/{requested} 轮 · HTTP 尝试 {sent} 条（含429）· 成功 {succeeded} 条"
        elif report.get("ok"):
            recovered = f" · 429 后自动重试恢复（完成等待 {report.get('rate_limit_waits', 0)} 次）" if report.get("rate_limited") else ""
            heading = f"发送完成：{completed}/{requested} 轮 · HTTP 尝试 {sent} 条（含429）· 成功 {succeeded} 条{recovered}"
        else:
            recovered = f" · 期间429共 {report.get('rate_limit_events', 0)} 次" if report.get("rate_limited") else ""
            heading = f"已停止：完成 {completed}/{requested} 轮 · HTTP 尝试 {sent} 条（含429）· 成功 {succeeded} 条{recovered}"
        self._add(run_prefix + heading, size=13, bold=True, pady=(2, 8))
        rows = [item for item in (report.get("activities") or []) if isinstance(item, dict)]
        frame = tk.Frame(self.body, bg=COLORS["bg"])
        frame.pack(fill="x", pady=(0, 10))
        columns = ("pass", "n", "activity", "http", "hash", "verdict", "rewards")
        tree = ttk.Treeview(
            frame, columns=columns, show="headings", height=max(3, min(len(rows), 8)),
            style="Results.Treeview", selectmode="none",
        )
        spec = (
            ("pass", "轮", 38), ("n", "#", 32), ("activity", "活动 ID", 104),
            ("http", "HTTP", 48), ("hash", "HashStatus", 118), ("verdict", "结果", 118),
            ("rewards", "奖励（mixId × amount）", 310),
        )
        for column, heading_text, width in spec:
            tree.heading(column, text=heading_text, anchor="w")
            tree.column(column, width=width, minwidth=width, anchor="w", stretch=(column == "rewards"))
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        for index, item in enumerate(rows, 1):
            pass_idx = str(item.get("pass_index", 1) or 1)
            if item.get("_placeholder"):
                values = (pass_idx, str(index), str(item.get("activity_id")), "—", "—", "未发送（已停止）", "—")
                tag = "skip"
            else:
                accepted = bool(item.get("accepted"))
                rewarded = bool(item.get("rewarded"))
                if rewarded:
                    verdict, tag = "已接受 · 有奖励", "ok"
                elif accepted:
                    verdict, tag = "已接受 · 无奖励", "warn"
                else:
                    verdict, tag = "未接受", "fail"
                rewards = " · ".join(
                    f"{reward.get('mixId')} × {reward.get('amount')}"
                    for reward in (item.get("rewards") or [])
                ) or "—"
                status = item.get("status")
                values = (
                    pass_idx, str(index), str(item.get("activity_id")),
                    str(status) if status is not None else "—",
                    item.get("hash_status") or "—", verdict, rewards,
                )
            tree.insert("", "end", values=values, tags=(tag,))
        tree.tag_configure("ok", foreground=COLORS["success"])
        tree.tag_configure("warn", foreground=COLORS["warning"])
        tree.tag_configure("fail", foreground=COLORS["danger"])
        tree.tag_configure("skip", foreground="#9ca3af")
        tree.pack(side="left", fill="x", expand=True)
        if len(rows) > tree.cget("height"):
            scroll.pack(side="right", fill="y")
        self._body_refs["result_tree"] = tree
        summary = gm.describe_stopped_reason(report)
        summary_color = COLORS["text"]
        if not report.get("ok"):
            summary_color = COLORS["warning"] if report.get("cancelled") else COLORS["danger"]
        self._add(summary, size=10, fg=summary_color, pady=(0, 10))
        row = self._button_row()
        if self._report_invalidates_session(report):
            self._primary(row, "已失效：清除会话并返回开始", self._reset_to_start)
            self._secondary(row, "保存脱敏诊断…", self._save_diagnostics, left=10)
            self._add(
                "服务器返回 HTTP 401/403：当前 token 已失效，不能继续用同一会话发送；重新登录取得的新会话需要重新抓取。可先保存脱敏诊断，再清除会话返回开始。已显式保存的加密保险库不会自动删除。",
                size=9, fg=COLORS["muted"], pady=(6, 0), wraplength=880,
            )
        elif self.token is not None and self.keyblock is not None:
            self._primary(row, "继续用当前会话测试", self._return_to_preview)
            self._secondary(row, "保存脱敏诊断…", self._save_diagnostics, left=10)
            self._secondary(row, "结束并清除会话", self._request_end_session, left=10)
            self._add(
                "本次结果不会消耗或吊销 token：只要测试期间没有重新登录，可返回预演修改奖励、轮数、模式或冷却后再次发送（每次仍会明确确认）。返回不会重新抓取、重新登录或联网探活。奖励由服务器决定；只有“结束并清除会话”才会丢弃内存中的 token 与签名材料（已显式保存的加密保险库不自动删除）。",
                size=9, fg=COLORS["muted"], pady=(6, 0), wraplength=880,
            )
        else:
            self._primary(row, "返回开始", self._reset_to_start)
            self._secondary(row, "保存脱敏诊断…", self._save_diagnostics, left=10)
            self._add("当前内存中没有可复用的会话；返回开始不会发送请求。", size=9, fg=COLORS["muted"], pady=(6, 0))

    def _build_capture_error(self) -> None:
        exc = self.capture_error
        row = self._button_row()
        if exc is None:
            self._add("没有可显示的错误信息。", size=10)
            return
        if exc.cleanup_complete is True:
            self._primary(row, "重新抓取", self._start_capture)
            self._secondary(row, "返回开始", self._reset_to_start, left=10)
        else:
            self._primary(row, "重试清理", self._start_cleanup)
            self._secondary(row, "返回开始", self._reset_to_start, left=10)
            self._add(
                "清理验证完成前不会返回会话 token，也不会重新开始抓取。请先完成清理。",
                size=10, fg=COLORS["warning"], pady=(10, 2),
            )
        self._add(
            f"错误代码：{exc.code} · 阶段：{exc.phase or '未知'} · 清理完成：{_tri(exc.cleanup_complete)}",
            size=9, fg=COLORS["muted"], pady=(8, 0),
        )
        if exc.cleanup_complete is True:
            self._add("hosts 已还原、临时 CA 已移除、中继已停止；可以安全重试。", size=10,
                      fg=COLORS["muted"], pady=(4, 0))

    def _build_plan_error(self) -> None:
        row = self._button_row()
        self._primary(row, "选择 helldivers2.exe…", self._choose_exe)
        self._secondary(row, "结束并清除会话", self._request_end_session, left=10)
        self._add(
            "抓取已完成且系统已恢复：hosts 已还原、临时 CA 已移除、中继已停止。尚未发送任何奖励请求。",
            size=10, fg=COLORS["muted"], pady=(10, 0),
        )

    def _build_cleanup(self) -> None:
        self._add("正在尝试还原 hosts、移除临时 CA 并停止本地服务…", size=12, bold=True, pady=(8, 6))
        self._add("如果弹出 UAC，请选择“是”。在清理验证完成前不要关闭窗口或强制结束程序。", size=10,
                  fg=COLORS["muted"])

    def _build_cleanup_error(self) -> None:
        row = self._button_row()
        self._primary(row, "重试清理", self._start_cleanup)
        self._secondary(row, "返回开始", self._reset_to_start, left=10)
        self._add(
            "如果仍然失败：不要强制结束程序。可保存脱敏诊断，并按诊断提示在终端运行 cleanup，然后回到这里重试。",
            size=10, fg=COLORS["warning"], pady=(10, 0),
        )

    def _build_send_error(self) -> None:
        row = self._button_row()
        if self.token is not None and self.keyblock is not None:
            self._primary(row, "返回预演（保留当前会话）", self._return_to_preview)
            self._secondary(row, "保存脱敏诊断…", self._save_diagnostics, left=10)
            self._secondary(row, "结束并清除会话", self._request_end_session, left=10)
            self._add("发送过程异常不会自动再次请求，也不会消耗或吊销 token。可保留当前会话返回预演，核对设置后再决定是否发送；或结束并清除内存中的 token 与签名材料。已显式保存的加密保险库不自动删除。", size=10,
                      fg=COLORS["muted"], pady=(10, 0), wraplength=880)
        else:
            self._primary(row, "返回开始", self._reset_to_start)
            self._secondary(row, "保存脱敏诊断…", self._save_diagnostics, left=10)
            self._add("不会自动重试。返回开始会清除内存中的会话与签名材料。", size=10,
                      fg=COLORS["muted"], pady=(10, 0))

    # -------------------------------------------------------- worker lifecycle
    def _launch(self, kind: str, work: Callable[[int], object]) -> None:
        self.op_seq += 1
        op = self.op_seq
        self.active_op = op
        self.active_kind = kind
        self.busy = True

        def runner() -> None:
            try:
                result = work(op)
            except BaseException as exc:  # delivered to the Tk thread; never re-raised there
                self.q.put(("worker_error", op, (kind, exc)))
            else:
                self.q.put(("worker_done", op, (kind, result)))

        threading.Thread(target=runner, name=f"hd2bc-{kind}", daemon=True).start()
        self._sync_chrome()

    def _poll_queue(self) -> None:
        if self._destroying:
            return
        self._poll_after_id = None
        try:
            while True:
                kind, op, payload = self.q.get_nowait()
                if op is not None and op != self.active_op:
                    continue
                if kind == "log":
                    self._add_diag(str(payload))
                elif kind == "capture_event":
                    self._on_capture_event(payload)
                elif kind == "send_event":
                    self._on_send_event(payload)
                elif kind == "worker_done":
                    done_kind, result = payload
                    self._handle_worker_done(done_kind, result)
                elif kind == "worker_error":
                    fail_kind, exc = payload
                    self._handle_worker_error(fail_kind, exc)
        except queue.Empty:
            pass
        if self._destroying:
            return
        try:
            self._update_countdown()
            self._poll_after_id = self.root.after(100, self._poll_queue)
        except tk.TclError:
            pass

    def _handle_worker_done(self, kind: str, result: object) -> None:
        self.busy = False
        self.active_op = None
        self.active_kind = None
        if kind in ("capture", "preview", "send") and self.close_requested:
            self._destroy_window()
            return
        if kind == "capture":
            self._on_capture_success(result)
        elif kind == "preview":
            self._on_preview_success(result)
        elif kind == "send":
            self._on_send_success(result)
        elif kind == "cleanup":
            self._on_cleanup_success(result)
        elif kind == "vault":
            self._on_vault_reuse_done(result)

    def _handle_worker_error(self, kind: str, exc: BaseException) -> None:
        self.busy = False
        self.active_op = None
        self.active_kind = None
        if kind == "capture":
            self._handle_capture_error(exc)
        elif kind == "preview":
            if self.close_requested:
                self._destroy_window()
                return
            self._handle_preview_error(exc)
        elif kind == "send":
            if self.close_requested:
                self._destroy_window()
                return
            self._handle_send_error(exc)
        elif kind == "cleanup":
            self._handle_cleanup_error(exc)
        elif kind == "vault":
            self.info_message = "无法复用已保存的 token（保险库不可读/解密失败或签名材料不可用）；请重新抓取。"
            self._add_diag(f"[vault] reuse failed: {type(exc).__name__}")
            self.phase = "start"; self._render()

    def _delete_saved_token(self) -> None:
        """Delete only the explicitly saved local vault after a default-No confirmation."""
        if self.busy:
            return
        meta = token_store.vault_metadata()
        if not meta.get("exists"):
            self.info_message = "没有可删除的已保存 token 保险库；本机没有保存的 token 副本。"
            self._render()
            return
        if meta.get("readable") and meta.get("token_sha8"):
            descriptor = f"sha8={meta.get('token_sha8')}"
        else:
            descriptor = "文件当前无法读取或格式不受支持"
        message = (
            f"将永久删除本机 Windows DPAPI 保险库中保存的 token（{descriptor}）。\n\n"
            "删除后 GUI 不能再复用这个 token；需要重新登录并抓取会话后，再显式保存新的副本。\n"
            "这里只删除本机保存的副本，不会撤销服务器会话，也不会清除或影响当前内存中的会话与游戏登录状态。\n\n"
            "确定删除已保存的 token 吗？"
        )
        if not messagebox.askyesno(title="删除已保存的 token？", message=message, icon="warning", default="no", parent=self.root):
            self._add_diag("[ui] saved-token delete cancelled")
            return
        self._add_diag("[ui] saved-token delete requested")
        try:
            removed = token_store.delete_token()
        except token_store.TokenStoreError as exc:
            self._add_diag(f"[vault] delete failed: {type(exc).__name__}")
            messagebox.showerror(
                "删除失败",
                "无法删除已保存的 token。请检查保险库文件权限后重试；也可在终端运行 python -m hd2bluecoin token delete（便携包使用 hd2-bluecoin.exe token delete）。",
                parent=self.root,
            )
            return
        # A deletion is an explicit opt-out of automatic re-saving on the next capture.
        self.save_token_var.set(False)
        self.vault_saved_for_session = False
        self.info_message = (
            "已删除保存的 token 保险库；本机不再保留该副本。需要时请重新勾选保存并重新抓取。" if removed else
            "保险库文件已不存在（可能已被其他程序删除）；本机没有保存的 token 副本。"
        )
        self._add_diag(f"[vault] saved token delete result removed={bool(removed)}")
        self._render()

    def _reuse_saved_token(self) -> None:
        if self.busy: return
        self._clear_secrets(); self.error_view = None; self.info_message = None
        self._add_diag("[ui] saved-token reuse requested; will probe liveness first")
        def work(_op: int):
            token = token_store.load_token(); keyblock, exe = gm.load_signing_material(None)
            result = probe_token(token=token, keyblock=keyblock, timeout=REQUEST_TIMEOUT)
            return token, keyblock, exe, result
        self._launch("vault", work)

    def _on_vault_reuse_done(self, result: object) -> None:
        if not isinstance(result, tuple) or len(result) != 4:
            self.info_message = "已保存 token 的探活返回异常；请重新抓取。"; self._render(); return
        token, keyblock, exe, probe = result
        state = probe.get("state") if isinstance(probe, dict) else "unknown"
        self._add_diag(f"[vault] probe state={state} status={probe.get('status') if isinstance(probe,dict) else None} sha8={token_sha8(str(token))}")
        if state != "valid":
            self.info_message = ("已保存的 token 已失效（通常是被重新登录的新会话取代）。请重新抓取；不要再用它发送。" if state == "invalid" else "暂时无法确认已保存 token 是否有效（网络/意外HTTP）；这不等于失效，请检查网络后重试探活。")
            self.phase = "start"; self._render(); return
        self.token = str(token); self.token_sha8 = token_sha8(self.token); self.keyblock = keyblock; self.exe_path = str(exe)
        self.capture_outcome = {"source": "vault", "probe_state": "valid", "probe_status": probe.get("status"), "token_sha8": self.token_sha8}
        self.preview_error = None; self.error_view = None; self.phase = "preview"
        self._add_diag("[vault] saved token probe valid; signing material loaded; no reward request sent")
        self._render()

    # ----------------------------------------------------------- capture flow
    def _start_capture(self) -> None:
        if self.busy:
            return
        self._clear_secrets()
        self._recheck_status()
        if not self.system_status.can_capture:
            self.phase = "start"
            self._render()
            return
        self.cancel_event = threading.Event()
        self.capture_error = None
        self.error_view = None
        self.info_message = None
        self.capture_outcome = None
        self.armed_game_requested = False
        self.events = []
        self.countdown_deadline = None
        self.capture_stage_phase = "preparing"
        self.capture_stage_text = CAPTURE_STAGE_TEXT["preparing"]
        self.phase = "capturing"
        self._add_diag("[ui] start capture")
        self._render()
        event_queue = self.q
        cancel_event = self.cancel_event

        def work(op: int) -> CaptureResult:
            return capture_session(
                timeout=CAPTURE_TIMEOUT, launch_game=False,
                log=lambda message: event_queue.put(("log", op, str(message))),
                progress=lambda event: event_queue.put(("capture_event", op, event)),
                cancel_event=cancel_event,
            )

        self._launch("capture", work)

    def _cancel_capture(self) -> None:
        if self.active_kind != "capture" or self.cancel_event is None:
            return
        self.cancel_event.set()
        self._add_diag("[ui] cancel requested")
        button = self._body_refs.get("cancel_btn")
        if button is not None:
            try:
                button.configure(state="disabled")
            except tk.TclError:
                pass
        self._set_status(
            "正在取消并恢复系统…",
            "取消会在安全节点生效：先还原 hosts，再移除临时 CA，最后停止中继。请稍候。",
            COLORS["accent"],
        )

    def _on_capture_event(self, event: CaptureEvent) -> None:
        self.events.append(event)
        if event.phase in ("preparing", "stale_cleanup", "resolving", "certificates", "starting", "arming"):
            self._add_diag(f"[capture] {event.phase}: {event.message}")
            self.capture_stage_phase = event.phase
            self.capture_stage_text = CAPTURE_STAGE_TEXT.get(event.phase, event.message)
            if self.phase == "capturing":
                self._set_status("正在准备本地抓取…", self.capture_stage_text, COLORS["accent"])
        elif event.phase == "armed":
            self._add_diag("[capture] armed: waiting for the game to reconnect")
            self.capture_stage_phase = "armed"
            self.phase = "armed"
            self.countdown_deadline = time.monotonic() + float(event.data.get("timeout", CAPTURE_TIMEOUT))
            self._render()
        elif event.phase == "waiting":
            self.capture_stage_phase = "waiting"
        elif event.phase == "captured":
            self._add_diag("[capture] captured a token (value withheld)")
            self.capture_stage_phase = "captured"
            self._set_token_close_hint(True)
            if self.phase in ("capturing", "armed"):
                self._set_status(
                    "已取得会话，正在恢复系统…",
                    "正在按顺序还原 hosts、移除临时 CA、停止中继；清理验证完成前不会返回会话。",
                    COLORS["accent"],
                )
        elif event.phase == "cleanup":
            self._add_diag("[capture] cleanup: hosts first, then CA, then stop services")
            self.capture_stage_phase = "cleanup"
            if self.phase in ("capturing", "armed"):
                self._set_status(
                    "正在恢复系统…",
                    "正在按顺序还原 hosts → 移除临时 CA → 停止中继。请稍候。",
                    COLORS["accent"],
                )
        elif event.phase == "error":
            pass
        elif event.phase == "complete":
            self.capture_stage_phase = "complete"

    def _handle_capture_error(self, exc: BaseException) -> None:
        self.cancel_event = None
        self._set_token_close_hint(False)
        self.countdown_deadline = None
        if not isinstance(exc, CaptureError):
            exc = CaptureError(f"{type(exc).__name__}: {exc}", code="capture_failed", phase="unknown")
        self.capture_error = exc
        self.error_view = gm.explain_capture_error(exc)
        self._add_diag(
            f"[capture] failed code={exc.code} phase={exc.phase} cleanup_complete={exc.cleanup_complete} "
            f"hosts_clean={exc.hosts_clean} cert_removed={exc.cert_removed}"
        )
        if exc.cleanup_complete is True:
            self.system_status = gm.ready_status(
                "就绪 · hosts 正常 · 未发现临时 CA",
                "抓取结束后已确认 hosts 恢复、临时 CA 移除、中继停止。",
            )
            self.system_unclean = False
        else:
            self.system_unclean = True
        if self.close_requested:
            if exc.cleanup_complete is True:
                self._destroy_window()
            else:
                self._start_cleanup()
            return
        if exc.code == "cancelled" and exc.cleanup_complete is True:
            self.info_message = "已取消抓取，系统已恢复原状（hosts 已还原、临时 CA 已移除、中继已停止）。"
            self.phase = "start"
            self._render()
            return
        self.phase = "capture_error"
        self._render()

    def _on_capture_success(self, result: object) -> None:
        if not isinstance(result, CaptureResult):
            self._handle_capture_error(CaptureError("capture returned an unexpected result type", code="capture_failed"))
            return
        self.token = result.token
        self.token_sha8 = token_sha8(result.token)
        self.vault_saved_for_session = False
        if self.save_token_var.get():
            try:
                token_store.save_token(self.token); self.vault_saved_for_session = True
                self._add_diag("[vault] token saved with Windows DPAPI current-user encryption")
            except token_store.TokenStoreError as exc:
                self._add_diag(f"[vault] encrypted save failed: {exc}")
                self.info_message = "抓取成功，但 token 未能写入加密保险库；本次 token 只保留在进程内存中。"
        self.capture_outcome = {
            "hosts_clean": bool(result.hosts_clean),
            "cert_removed": bool(result.cert_removed),
            "elapsed_seconds": result.elapsed_seconds,
            "token_sha8": self.token_sha8,
            "token_length": 36,
            "drain_complete": result.drain_complete,
            "drain_seconds": result.drain_seconds,
            "drain_force_closed": result.drain_force_closed,
            "drain_graceful_closed": result.drain_graceful_closed,
        }
        self.system_status = gm.ready_status(
            "抓取成功 · 系统已恢复",
            "hosts 已还原、临时 CA 已移除、本地中继已停止；" + (
                "token 已按选择保存为当前 Windows 用户的 DPAPI 加密副本，本次进程仍在内存中保留会话。"
                if self.vault_saved_for_session else "本次会话 token 只保存在进程内存中。"
            ),
        )
        self.system_unclean = False
        self.countdown_deadline = None
        self.cancel_event = None
        self._add_diag(
            f"[capture] success: hosts_clean=True cert_removed=True sha8={self.token_sha8} "
            f"drain_complete={result.drain_complete} drain_seconds={result.drain_seconds} "
            f"graceful_closed={result.drain_graceful_closed} force_closed={result.drain_force_closed}"
        )
        self.phase = "previewing"
        self._render()
        token = self.token
        exe_path = self.exe_path
        event_queue = self.q
        selected_activities = (activity_for_reward_mix(self._selected_reward_mix_id()),)

        def work(op: int) -> tuple[bytes, object]:
            keyblock, actual_exe = gm.load_signing_material(exe_path)
            validate_run_inputs(
                token=token, ua=LEGACY_UA, key_id=LEGACY_KEY_ID, keyblock=keyblock,
                activities=selected_activities, timeout=REQUEST_TIMEOUT,
                delay=DEFAULT_DELAY_SECONDS,
            )
            return keyblock, actual_exe

        self._launch("preview", work)

    # ----------------------------------------------------------- preview flow
    def _on_preview_success(self, result: object) -> None:
        keyblock, actual_exe = result  # type: ignore[misc]
        self.keyblock = keyblock
        self.exe_path = str(actual_exe)
        self.preview_error = None
        self.error_view = None
        self.phase = "preview"
        self._add_diag(f"[preview] signing material loaded from {actual_exe.name}; 512 bytes; no network request")
        self._render()

    def _handle_preview_error(self, exc: BaseException) -> None:
        self.preview_error = exc
        self.error_view = gm.explain_preview_error(exc)
        self._add_diag(f"[preview] failed: {type(exc).__name__}: {str(exc)[:200]}")
        self.phase = "plan_error"
        self._render()

    def _choose_exe(self) -> None:
        if self.busy:
            return
        path = filedialog.askopenfilename(
            parent=self.root, title="选择 helldivers2.exe",
            filetypes=[("游戏主程序", "helldivers2.exe"), ("Windows 可执行文件", "*.exe"), ("所有文件", "*.*")],
        )
        if not path:
            return
        self.exe_path = path
        self.preview_error = None
        self.error_view = None
        self.phase = "previewing"
        self._add_diag("[ui] user selected a game exe manually")
        self._render()
        token = self.token
        exe_path = self.exe_path
        event_queue = self.q
        selected_activities = (activity_for_reward_mix(self._selected_reward_mix_id()),)

        def work(op: int) -> tuple[bytes, object]:
            keyblock, actual_exe = gm.load_signing_material(exe_path)
            validate_run_inputs(
                token=token, ua=LEGACY_UA, key_id=LEGACY_KEY_ID, keyblock=keyblock,
                activities=selected_activities, timeout=REQUEST_TIMEOUT,
                delay=DEFAULT_DELAY_SECONDS,
            )
            return keyblock, actual_exe

        self._launch("preview", work)

    def _selected_reward_mix_id(self) -> int:
        return reward_mix_from_label(self.reward_choice_var.get())

    def _confirm_and_send(self) -> None:
        if self.busy or self.token is None or self.keyblock is None: return
        try:
            plan = gm.parse_mode_send_plan(self.send_mode_var.get(), self.passes_var.get(), self.pass_interval_var.get(), self.batch_size_var.get(), self.batch_count_var.get(), self.batch_cooldown_var.get())
            mix_id = self._selected_reward_mix_id(); activity_id = activity_for_reward_mix(mix_id)
        except ValueError as exc:
            messagebox.showwarning("发送设置无效", str(exc), parent=self.root); return
        passes=plan["passes"]; mode=plan["mode"]; label=REWARD_LABELS[mix_id]
        medal_note=("（说明：奖章只发送活动 170839374 一次；响应会同时列出 1276729503 可用余额与 2398121714 累计总数，它们是一次发奖的两项记账，不是两次奖励。）\n\n" if mix_id == MEDALS_AVAILABLE_MIX_ID else "")
        if mode == "burst":
            pace = (f"短间隔连发后长等待：每批 {plan['batch_size']} 条 × {plan['batch_count']} 批 = 总轮数 {passes}，"
                    f"批内连续发送，每个满批后（下一批前）冷却 {plan['batch_cooldown']:g} 秒")
            warn = ""
            if plan["batch_cooldown"] < 60:
                warn += "• 注意：批后冷却低于实测完整恢复范围约58–60秒，可能触发429或只恢复部分额度\n"
            if plan["batch_size"] >= 9:
                warn += "• 注意：每批9条及以上达到观察到的失败边界，不保证整批成功；默认8条/批留余量\n"
        else:
            pace = f"稳妥间隔：每轮成功后等待 {plan['pass_interval']:g} 秒"
            warn = f"• 注意：轮间冷却低于实测安全默认 {DEFAULT_PASS_INTERVAL_SECONDS:g} 秒，更容易触发 HTTP 429\n" if passes > 1 and plan['pass_interval'] < DEFAULT_PASS_INTERVAL_SECONDS else ""
        title = "确认发送一次（仅 1 条）" if passes == 1 else (f"确认短间隔连发：每批 {plan['batch_size']} 条 × {plan['batch_count']} 批 = {passes} 轮" if mode == "burst" else f"确认连续发送 {passes} 轮")
        message = (
            f"将复用同一会话发送 {passes} 轮，每轮只发送所选的一种奖励：\n{label}\n"
            f"对应活动：{activity_id}；每轮仅 1 条签名 POST，计划成功 {passes} 条，不会同时发送另外两个活动。\n\n" + medal_note +
            f"• 发送模式：{pace}\n"
            "• 每轮只请求所选活动；每条（含429后的重试）重新生成随机字段并重新签名\n"
            f"• HTTP 429 不再立即终止：等待约 {DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS:g} 秒后重试同一待完成轮，最多 {DEFAULT_MAX_RATE_LIMIT_RETRIES} 次等待/次运行；用尽后停止\n"
            "• 其他失败、空奖励或网络错误立即停止，不重试那些错误；不并发；冷却/等待期间可停止\n" + warn +
            "• 仅限你自己的测试账号；可能违反游戏服务条款并带来账号风险；奖励由服务器决定，不保证可重复领取\n\n"
            f"确认现在发送这 {passes} 轮吗？"
        )
        if not messagebox.askyesno(title=title, message=message, icon="warning", default="no", parent=self.root): return
        self._start_sending()

    def _start_sending(self) -> None:
        if self.busy or self.token is None or self.keyblock is None:
            return
        try:
            plan = gm.parse_mode_send_plan(self.send_mode_var.get(), self.passes_var.get(), self.pass_interval_var.get(), self.batch_size_var.get(), self.batch_count_var.get(), self.batch_cooldown_var.get())
            passes=plan["passes"]; mode=plan["mode"]
            interval=plan["pass_interval"] if plan["pass_interval"] is not None else DEFAULT_PASS_INTERVAL_SECONDS
            mix_id = self._selected_reward_mix_id(); activity_id = activity_for_reward_mix(mix_id)
        except ValueError as exc:
            messagebox.showwarning("发送设置无效", str(exc), parent=self.root); return
        token = self.token
        keyblock = self.keyblock
        self.report = None
        self.send_error = None
        self.error_view = None
        self.session_runs += 1
        self.send_passes_requested = passes
        self.send_reward_mix_id = mix_id
        self.send_mode = mode; self.send_batch_size = plan["batch_size"]; self.send_batch_cooldown = plan["batch_cooldown"]
        self.send_live_title = ""; self.send_live_detail = ""
        self.send_cancel_event = threading.Event()
        cancel_event = self.send_cancel_event
        self.phase = "sending"
        interval_note = (f"pass_interval={plan['pass_interval']:g}s"
                         if plan["pass_interval"] is not None else "pass_interval=ignored")
        self._add_diag(
            f"[ui] user confirmed {passes} pass(es), mode={mode}, {interval_note}, "
            f"batch_size={plan['batch_size']}, batch_count={plan['batch_count']}, batch_cooldown={plan['batch_cooldown']}, "
            f"reward_mix_id={mix_id}, activity_id={activity_id}, session_run={self.session_runs}"
        )
        self._render()

        event_queue = self.q
        def work(op: int) -> dict:
            return redeem_passes(
                token=token, keyblock=keyblock, timeout=REQUEST_TIMEOUT,
                delay=DEFAULT_DELAY_SECONDS, passes=passes, pass_interval=interval,
                reward_mix_id=mix_id, send_mode=mode, batch_size=plan["batch_size"],
                batch_cooldown=plan["batch_cooldown"] if plan["batch_cooldown"] is not None else DEFAULT_BATCH_COOLDOWN_SECONDS,
                rate_limit_cooldown=DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS, max_rate_limit_retries=DEFAULT_MAX_RATE_LIMIT_RETRIES,
                cancel_event=cancel_event, progress=lambda event: event_queue.put(("send_event", op, event)),
            )

        self._launch("send", work)

    def _on_send_event(self, event: dict) -> None:
        if not isinstance(event, dict): return
        kind=event.get("event"); passes=self.send_passes_requested or 1
        if kind == "cooldown":
            seconds=float(event.get("waited_seconds") or 0)
            if event.get("kind") == "rate_limit":
                self.send_live_title=f"遇到 HTTP 429 限流：冷却 {seconds:g} 秒后重试第 {event.get('pass_index')} 轮…"
                self.send_live_detail="这是可恢复限流，不是 token 失效。等待期间可点“停止后续轮次”立即取消；有界重试用尽才会终止。"
            else:
                self.send_live_title=f"已完成一批：长冷却 {seconds:g} 秒后继续下一轮…"
                self.send_live_detail=f"已完成 {event.get('completed_passes')} 个成功轮次；下一轮 {event.get('next_pass_index')}。等待期间可停止，不会开始新请求。"
            self._add_diag(f"[send] cooldown kind={event.get('kind')} waited_seconds={seconds:g} pass={event.get('pass_index', event.get('next_pass_index'))}")
        elif kind == "resume":
            self.send_live_title=f"冷却结束，继续发送（{passes} 轮计划）…"
            self.send_live_detail="同一会话复用；每条重新签名。可点“停止后续轮次”。"
        elif kind == "pass_done":
            self.send_live_title=f"正在发送：已完成 {event.get('passes_completed')}/{passes} 轮…"
            self.send_live_detail="HTTP429会自动等待后重试待完成轮；其他失败即停。可点“停止后续轮次”。"
        else: return
        if self.phase == "sending": self._render_status()

    def _cancel_sending(self) -> None:
        if self.active_kind != "send" or self.send_cancel_event is None: return
        self.send_cancel_event.set()
        self._add_diag("[ui] stop requested; no new pass after the current one")
        button = self._body_refs.get("stop_send_btn")
        if button is not None:
            try:
                button.configure(state="disabled")
            except tk.TclError:
                pass
        self._set_status(
            "正在停止后续轮次…",
            "正在冷却时立即停止；正在请求中则等该请求返回。不会开始下一轮或再次重试，已完成的整轮会保留。",
            COLORS["accent"],
        )

    def _on_send_success(self, report: object) -> None:
        self.send_cancel_event = None
        if not isinstance(report, dict):
            self._handle_send_error(RuntimeError("redeem_passes returned an unexpected result type"))
            return
        self.report = report
        self._add_diag(
            f"[send] finished ok={report.get('ok')} passes={report.get('passes_completed')}/"
            f"{report.get('passes_requested')} attempts={report.get('requests_sent')}/{report.get('activity_total')} "
            f"succeeded={report.get('requests_succeeded')} mode={report.get('send_mode')} "
            f"reward_mix_id={report.get('reward_mix_id')} rate_limited={report.get('rate_limited')} "
            f"rate_limit_events={report.get('rate_limit_events')} rate_limit_waits={report.get('rate_limit_waits')} "
            f"cancelled={report.get('cancelled')} stopped_reason={report.get('stopped_reason')}"
        )
        self.phase = "result"
        self._render()

    def _handle_send_error(self, exc: BaseException) -> None:
        self.send_cancel_event = None
        self.send_error = exc
        self.error_view = gm.explain_send_error(exc)
        self._add_diag(f"[send] failed: {type(exc).__name__}: {str(exc)[:200]}")
        self.phase = "send_error"
        self._render()

    # -------------------------------------------------------------- cleanup
    def _on_cleanup_button(self) -> None:
        if self.busy:
            return
        if self.token is not None:
            confirmed = messagebox.askyesno(
                title="清理残留",
                message="清理会检查并恢复 hosts 与临时 CA，并结束当前会话（未发送的会话将丢弃）。继续吗？",
                icon="warning", default="no", parent=self.root,
            )
            if not confirmed:
                return
        self._start_cleanup()

    def _start_cleanup(self) -> None:
        if self.busy:
            return
        self.cleanup_error = None
        self.error_view = None
        self.info_message = None
        self.cancel_event = None
        self.countdown_deadline = None
        self.phase = "cleanup"
        self._add_diag("[ui] cleanup requested")
        event_queue = self.q

        def work(op: int) -> dict:
            return cleanup_stale_capture(log=lambda message: event_queue.put(("log", op, str(message))))

        self._render()
        self._launch("cleanup", work)

    def _on_cleanup_success(self, result: object) -> None:
        if self.close_requested:
            self._destroy_window()
            return
        self.system_unclean = False
        self.cleanup_error = None
        cleaned = bool(result.get("cleaned")) if isinstance(result, dict) else False
        if cleaned:
            self.info_message = "清理完成：hosts 已确认干净，临时 CA 已移除，中继已停止。"
        else:
            self.info_message = "清理检查完成：未发现本工具留下的可恢复状态，hosts 没有冲突映射。"
        self._add_diag("[cleanup] " + self.info_message)
        self._clear_secrets()
        self.capture_error = None
        self.error_view = None
        self.phase = "start"
        self._recheck_status()
        self._render()

    def _handle_cleanup_error(self, exc: BaseException) -> None:
        self.close_requested = False
        if not isinstance(exc, CaptureError):
            exc = CaptureError(f"{type(exc).__name__}: {exc}", code="capture_failed", phase="cleanup")
        self.cleanup_error = exc
        self.system_unclean = True
        self.error_view = gm.explain_capture_error(exc)
        self._add_diag(
            f"[cleanup] failed code={exc.code} phase={exc.phase} hosts_clean={exc.hosts_clean} "
            f"cert_removed={exc.cert_removed} cleanup_complete={exc.cleanup_complete}"
        )
        self.phase = "cleanup_error"
        self._render()

    def _recheck_status(self) -> None:
        self.system_status = gm.inspect_system_status()
        if self.system_status.level == "needs_cleanup":
            self.system_unclean = True
        elif self.system_status.level == "ready":
            self.system_unclean = False

    def _recheck_and_render(self) -> None:
        if self.busy:
            return
        self._recheck_status()
        self.phase = "start"
        self.error_view = None
        self._render()

    def _clear_secrets(self) -> None:
        self._set_token_close_hint(False)
        self.token = None
        self.token_sha8 = None
        self.keyblock = None
        self.report = None
        self.exe_path = None
        self.send_error = None
        self.preview_error = None
        self.send_cancel_event = None
        self.send_passes_requested = None
        self.send_reward_mix_id = None
        self.send_live_title = ""; self.send_live_detail = ""
        self.session_runs = 0

    def _return_to_preview(self) -> None:
        """Keep the in-memory token and return to the repeated-test settings page."""
        if self.busy or self.token is None or self.keyblock is None:
            return
        if self._report_invalidates_session():
            return
        self.send_error = None
        self.error_view = None
        self.info_message = None
        self.send_live_title = ""; self.send_live_detail = ""
        self.send_cancel_event = None
        self.phase = "preview"
        self._add_diag(
            f"[ui] retest requested: reusing in-memory session sha8={self.token_sha8}; "
            f"runs_started={self.session_runs}; no capture/load/request performed"
        )
        self._render()

    def _request_end_session(self) -> None:
        """Explicitly end the in-memory test session; a saved encrypted vault is untouched."""
        if self.busy:
            return
        if self.token is not None:
            confirmed = messagebox.askyesno(
                title="结束并清除会话",
                message=("将结束当前测试会话，并从内存清除 token 与签名材料，回到开始页。\n\n"
                         "已显式保存的 Windows DPAPI 加密保险库不会被删除；如需删除，请使用 token delete 或手动删除保险库文件。\n\n确定结束吗？"),
                icon="warning", default="no", parent=self.root,
            )
            if not confirmed:
                return
        self._add_diag("[ui] user ended session; clearing in-memory token and signing material")
        self._reset_to_start()

    def _reset_to_start(self) -> None:
        if self.busy:
            return
        self._clear_secrets()
        self.capture_error = None
        self.cleanup_error = None
        self.error_view = None
        self.capture_outcome = None
        self.events = []
        self.countdown_deadline = None
        self.cancel_event = None
        self.armed_game_requested = False
        self.passes_var.set("1")
        self.pass_interval_var.set(f"{DEFAULT_PASS_INTERVAL_SECONDS:g}")
        self.send_mode_var.set(SEND_MODE_OPTIONS[0][1])
        self.batch_size_var.set(str(DEFAULT_BATCH_SIZE))
        self.batch_count_var.set(str(DEFAULT_BATCH_COUNT))
        self.batch_cooldown_var.set(f"{DEFAULT_BATCH_COOLDOWN_SECONDS:g}")
        self.save_token_var.set(False)
        self.vault_saved_for_session = False
        self.reward_choice_var.set(DEFAULT_REWARD_LABEL)
        self.send_mode = DEFAULT_SEND_MODE; self.send_batch_size = None; self.send_batch_cooldown = None
        self.send_live_title = ""; self.send_live_detail = ""
        self.info_message = None
        self._recheck_status()
        self.phase = "start"
        self._render()

    # ---------------------------------------------------------- game + diagnostics
    def _on_open_game(self) -> None:
        try:
            gm.request_steam_launch()
        except Exception:
            messagebox.showwarning(
                "无法请求 Steam 启动",
                "请从 Steam 手动启动《HELLDIVERS 2》，并在启动后登录你的测试账号。",
                parent=self.root,
            )
            return
        self.armed_game_requested = True
        self._add_diag("[ui] requested Steam launch via steam://rungameid/553850")
        note = self._body_refs.get("launch_note")
        if note is not None:
            note.configure(text="已向 Steam 请求启动游戏。若没有反应，请从 Steam 手动启动。")

    def _update_countdown(self) -> None:
        if self.phase != "armed" or self.countdown_deadline is None:
            return
        label = self._body_refs.get("countdown")
        if label is None:
            return
        try:
            remaining = max(0, int(math.ceil(self.countdown_deadline - time.monotonic())))
            text = f"等待剩余约 {remaining} 秒…" if remaining > 0 else "等待即将结束，正在自动恢复…"
            label.configure(text=text)
        except tk.TclError:
            pass

    def _toggle_diag(self) -> None:
        self.diag_visible = not self.diag_visible
        if self.diag_visible:
            self.diag_frame.grid()
            self.diag_btn.configure(text="隐藏诊断 ▴")
            self._refresh_diag_text()
        else:
            self.diag_frame.grid_remove()
            self.diag_btn.configure(text="显示诊断 ▾")

    def _add_diag(self, text: str) -> None:
        self.diag_lines.append(text)
        if len(self.diag_lines) > 800:
            self.diag_lines = self.diag_lines[-600:]
        if self.diag_visible:
            self._refresh_diag_text()

    def _refresh_diag_text(self) -> None:
        try:
            self.diag_text.configure(state="normal")
            self.diag_text.delete("1.0", "end")
            self.diag_text.insert("1.0", "\n".join(self.diag_lines[-400:]) or "暂无诊断信息。")
            self.diag_text.see("end")
            self.diag_text.configure(state="disabled")
        except tk.TclError:
            pass

    def _diagnostics_snapshot(self) -> dict:
        payload = gm.build_diagnostics(
            version=__version__, status=self.system_status, phase=self.phase, events=self.events,
            report=self.report, messages=self.diag_lines, token=self.token,
            capture_outcome=self.capture_outcome, capture_error=self.capture_error,
            cleanup_error=self.cleanup_error,
        )
        payload["session_test_runs"] = self.session_runs
        return payload

    def _save_diagnostics(self) -> None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = filedialog.asksaveasfilename(
            parent=self.root, title="保存脱敏诊断",
            defaultextension=".json", initialfile=f"hd2-bluecoin-diagnostics-{stamp}.json",
            filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            import json
            from pathlib import Path
            data = self._diagnostics_snapshot()
            fp = Path(path)
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("保存失败", f"无法保存诊断文件：{type(exc).__name__}: {exc}", parent=self.root)
            return
        self._add_diag(f"[ui] diagnostics saved to {fp.name}")
        messagebox.showinfo(
            "已保存脱敏诊断",
            f"已保存：{fp}\n\n文件不包含会话 token、X-Signature、请求字段、奖励账号 ID、原始响应或 keyblock。",
            parent=self.root,
        )

    # ------------------------------------------------------------- window close
    def _on_close(self) -> None:
        if self._destroying:
            return
        if self.busy:
            self.close_requested = True
            self._add_diag("[ui] window close requested while busy")
            if self.active_kind == "capture" and self.cancel_event is not None:
                self.cancel_event.set()
                self._set_status(
                    "正在取消并恢复系统…",
                    "窗口会在 hosts 与临时证书恢复完成后自动关闭。请不要强制结束程序。",
                    COLORS["accent"],
                )
            elif self.active_kind == "send" and self.send_cancel_event is not None:
                self.send_cancel_event.set()
                self._set_status(
                    "正在停止后续轮次…",
                    "当前一轮完成后将自动关闭窗口；不会开始下一轮，也不会继续自动重试。",
                    COLORS["accent"],
                )
            else:
                self._set_status(
                    "正在完成当前操作，完成后将自动关闭窗口…",
                    "当前步骤不能安全中断，请稍候。",
                    COLORS["accent"],
                )
            return
        if self.system_unclean:
            self.close_requested = True
            self._start_cleanup()
            return
        self._destroy_window()

    def _destroy_window(self) -> None:
        if self._destroying:
            return
        self._destroying = True
        self._clear_secrets()
        self.cancel_event = None
        self.countdown_deadline = None
        after_id = self._poll_after_id
        self._poll_after_id = None
        try:
            if after_id is not None:
                self.root.after_cancel(after_id)
        except tk.TclError:
            pass
        try:
            self.progress.stop()
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def main(argv: list[str] | None = None) -> int:
    root = tk.Tk()
    try:
        from .runtime import resource_root
        icon = resource_root() / "hd2bluecoin.ico"
        if icon.is_file():
            root.iconbitmap(default=str(icon))
    except Exception:
        pass
    app = BlueCoinApp(root)
    smoke_file = os.environ.get("HD2_BLUECOIN_GUI_SMOKE_FILE")
    if smoke_file:
        # Offline build-time initialization check used by tools/build_portable.py.
        # It never invokes capture/redeem, and only writes non-secret UI state.
        try:
            root.withdraw()
            root.update_idletasks()
            root.update()
            import json
            from pathlib import Path
            payload = {
                "ok": True,
                "app_version": __version__,
                "phase": app.phase,
                "system_level": app.system_status.level,
                "can_capture": app.system_status.can_capture,
                "root_children": len(root.winfo_children()),
            }
            Path(smoke_file).write_text(
                json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8",
            )
        finally:
            app._destroy_window()
        return 0
    live_test_file = os.environ.get("HD2_BLUECOIN_GUI_LIVE_TEST_FILE")
    if live_test_file:
        from pathlib import Path

        from .gui_live_test import LiveTestController

        controller = LiveTestController(app, root, Path(live_test_file))
        root.after(150, controller.tick)
        root.mainloop()
        return 0 if controller.success else 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
