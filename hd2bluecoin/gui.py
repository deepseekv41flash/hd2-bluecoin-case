"""Thin Tkinter/ttk single-window GUI for hd2-bluecoin-case.

The GUI is intentionally a coordinator over the existing CLI core: capture
(with progress + cooperative cancel), in-memory dry-run preview, one explicit
confirmation before a single redeem pass, per-activity results, always-visible
cleanup and a sanitized diagnostics export.  The session token is never
written to disk, displayed, logged or put on a command line by this module.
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
    LEGACY_KEY_ID, LEGACY_UA, MAX_PASSES, MEDALS_AVAILABLE_MIX_ID, MEDALS_TOTAL_MIX_ID,
    REQUISITION_MIX_ID, SUPER_CREDITS_MIX_ID, activity_for_reward_mix, redeem_passes,
    validate_run_inputs,
)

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
STEPS = ("1  抓取会话", "2  预演", "3  确认发送", "4  结果")
REWARD_OPTIONS = (
    (SUPER_CREDITS_MIX_ID, "超级货币 Super Credits · mixId 2254107389 · 活动 2140130854"),
    (MEDALS_AVAILABLE_MIX_ID, "奖章余额 Medals · mixId 1276729503 · 活动 170839374"),
    (REQUISITION_MIX_ID, "申购点 Requisition · mixId 3608481516 · 活动 1967761220"),
    (MEDALS_TOTAL_MIX_ID, "奖章累计总数 · mixId 2398121714 · 同一活动 170839374（别名）"),
)
REWARD_LABELS: dict[int, str] = dict(REWARD_OPTIONS)
DEFAULT_REWARD_LABEL = REWARD_LABELS[DEFAULT_REWARD_MIX_ID]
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
        self.passes_var = tk.StringVar(master=root, value="1")
        self.pass_interval_var = tk.StringVar(
            master=root, value=f"{DEFAULT_PASS_INTERVAL_SECONDS:g}"
        )
        self.reward_choice_var = tk.StringVar(master=root, value=DEFAULT_REWARD_LABEL)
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
                tk.Label(steps, text="  →  ", font=(FONT, 10), fg="#9ca3af", bg=COLORS["bg"]).pack(side="left")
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
        label = self._mk_label(parent or self.body, text, size=size, bold=bold, fg=fg, bg=bg,
                               wraplength=wraplength)
        label.pack(fill="x", anchor="w", pady=pady)
        return label

    def _card(self, parent: tk.Misc | None = None) -> tuple[tk.Frame, tk.Frame]:
        card = tk.Frame(
            parent or self.body, bg=COLORS["card"],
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
            self._set_status(
                "预演已就绪（尚未发送任何请求）",
                "hosts 已还原、临时 CA 已移除、本地中继已停止。请核对下方内容，再确认是否发送。",
                COLORS["success"],
            )
        elif phase == "sending":
            passes = self.send_passes_requested or 1
            mix_id = self.send_reward_mix_id
            reward_note = f"每轮仅发送所选 mixId {mix_id} 对应的一条请求" if mix_id is not None else "每轮仅发送所选奖励的一条请求"
            if passes > 1:
                self._set_status(
                    f"正在连续发送：最多 {passes} 轮 / {passes} 条…",
                    f"{reward_note}；同一会话复用，每轮成功后按设定冷却再继续。"
                    "任何失败、空奖励或 HTTP 429 会立即停止；不重试、不并发。可点“停止后续轮次”。",
                    COLORS["accent"],
                )
            else:
                self._set_status(
                    "正在发送一次（仅 1 条）…",
                    f"{reward_note}；不重试、不循环、不并发。请等待结果，不要关闭窗口。",
                    COLORS["accent"],
                )
        elif phase == "result":
            report = self.report or {}
            sent = report.get("requests_sent", 0)
            total = report.get("activity_total", report.get("passes_requested", 1) or 1)
            requested = report.get("passes_requested", 1) or 1
            completed = report.get("passes_completed", 1 if report.get("ok") else 0) or 0
            if report.get("cancelled"):
                self._set_status(
                    "已停止：后续轮次未发送",
                    f"完成 {completed}/{requested} 轮，共发送 {sent} 条；未重试。逐项结果见下方。",
                    COLORS["warning"],
                )
            elif report.get("rate_limited"):
                self._set_status(
                    "已停止：服务器返回 HTTP 429 限流",
                    f"完成 {completed}/{requested} 轮，共发送 {sent}/{total} 条；已立即停止，未重试。",
                    COLORS["danger"],
                )
            elif report.get("ok"):
                self._set_status(
                    "已完成：计划的所有轮次均被接受并返回奖励" if requested > 1 else "已完成：所选奖励的请求已被接受并返回奖励",
                    f"完成 {completed}/{requested} 轮，共 {sent}/{total} 条，未重试。逐项结果见下方。",
                    COLORS["success"],
                )
            else:
                self._set_status(
                    "已停止：没有继续发送剩余请求",
                    f"完成 {completed}/{requested} 轮，已发送 {sent}/{total} 条，未重试。原因与后续动作见下方。",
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
        if self.phase == "sending":
            return 2
        if self.phase in ("result", "send_error"):
            return 3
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
        for child in self.body.winfo_children():
            child.destroy()
        self._body_refs = {}
        self._render_steps()
        builder = getattr(self, f"_build_{self.phase}", None)
        if builder is None:
            builder = self._build_fallback
        builder()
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
        row = self._button_row()
        if st.needs_cleanup:
            self._primary(row, "清理残留", self._start_cleanup)
            self._secondary(row, "重新检查状态", self._recheck_and_render, left=10)
        elif not st.can_capture:
            self._primary(row, "重新检查状态", self._recheck_and_render)
        else:
            self._primary(
                row, "开始抓取会话", self._start_capture,
                state=("disabled" if self.busy else "normal"),
            )
        self._add("流程：抓取会话 → 预演（不联网）→ 选一种奖励 → 明确确认 → 每轮仅发送所选 1 条。", size=12, bold=True, pady=(2, 10))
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
        self._add(
            "• 会话 token 只保存在本程序内存中，不写入磁盘。本步骤不会发送任何奖励请求。",
            size=10, bg=COLORS["card"], parent=inner, pady=(0, 0),
        )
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

    def _build_preview(self) -> None:
        self._add("本次预演与连续发送设置", size=14, bold=True, pady=(2, 8))
        card, inner = self._card()
        card.pack(fill="x", pady=(0, 8))
        self._add(f"会话：已获取 · 长度 36 · sha8={self.token_sha8 or '—'}", size=10,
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
            "奖章的两个 mixId 来自同一活动：选“奖章余额”或“奖章累计总数”都只发送一次活动 170839374，"
            "服务器会同时返回可用奖章与累计总数两项。",
            size=9, fg=COLORS["muted"], bg=COLORS["card"], parent=plan_inner, pady=(0, 6), wraplength=820,
        )
        self._add("同一会话连续发送（可选）", size=10, bold=True, fg=COLORS["accent"],
                  bg=COLORS["card"], parent=plan_inner, pady=(0, 3))
        plan_row = tk.Frame(plan_inner, bg=COLORS["card"])
        plan_row.pack(fill="x", pady=(0, 3))
        tk.Label(plan_row, text="轮数（1–20）", font=(FONT, 10), fg=COLORS["text"],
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
            f"默认 1 轮、只发送所选奖励 1 条；多轮默认冷却 {DEFAULT_PASS_INTERVAL_SECONDS:g} 秒。"
            "每轮成功后等待冷却再继续；较低冷却更易触发 HTTP 429。多轮复用本次会话（不重新抓取、token 仍只在内存），"
            "每轮请求都重新生成随机字段并重新签名。",
            size=9, fg=COLORS["muted"], bg=COLORS["card"], parent=plan_inner, pady=(0, 0), wraplength=820,
        )
        rules = (
            "• 每轮只请求所选 mixId 对应的那一个活动（1 条）；只有 HTTP 200、HashStatus: SignatureValid 且 rewards 非空才算成功\n"
            "• 成功一轮后才等待轮间冷却；低于默认冷却会提示限流风险，首个失败、空奖励或 HTTP 429 立即停止全部后续轮次\n"
            "• 不自动重试、不并发、不会发送 /Mission/end；不再在一轮内连发三个活动\n"
            "• 奖励由服务器决定；复用会话不保证可重复领取。只显示 mixId × amount"
        )
        rules_card, rules_inner = self._card()
        rules_card.pack(fill="x", pady=(0, 8))
        self._add(rules, size=10, bg=COLORS["card"], parent=rules_inner, pady=(0, 0))
        row = self._button_row()
        self._primary(row, "确认发送（按上方轮数）", self._confirm_and_send)
        self._secondary(row, "不发送，结束并清除会话", self._reset_to_start, left=10)
        self._add("点击后还会弹出一次确认；确认前不会联网。发送中可停止后续轮次。", size=9, fg=COLORS["muted"], pady=(2, 0))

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
            self._add("同一 token 复用；每轮只发一条请求，成功后等待设定冷却再继续。遇到首个失败、空奖励或 HTTP 429 会立即停止。",
                      size=10, fg=COLORS["muted"], pady=(0, 4))
            self._add("每轮请求都会重新生成随机字段并重新签名；只保留响应中的 mixId 与 amount。",
                      size=10, fg=COLORS["muted"])
            row = self._button_row()
            stop = ttk.Button(
                row, text="停止后续轮次", style="Secondary.TButton", command=self._cancel_sending,
            )
            stop.pack(side="left")
            self._body_refs["stop_send_btn"] = stop
            self._add("停止不会中断已开始的当前轮；当前一轮结束后不再开始下一轮，也不会重试。",
                      size=9, fg=COLORS["muted"], pady=(2, 0))
        else:
            self._add("正在发送所选奖励，最多 1 条请求…", size=13, bold=True, pady=(8, 6), wraplength=820)
            self._add(f"本次所选：{label}", size=10, fg=COLORS["accent"], wraplength=820)
            self._add("不会同时发送另外两个活动。请求重新生成随机字段并重新签名；只保留响应中的 mixId 与 amount。", size=10,
                      fg=COLORS["muted"], pady=(0, 4))
            self._add("单条超时约 20 秒。请勿关闭窗口或断开网络。", size=10, fg=COLORS["muted"])

    def _build_result(self) -> None:
        report = self.report or {}
        requested = int(report.get("passes_requested", 1) or 1)
        completed = int(report.get("passes_completed", 1 if report.get("ok") else 0) or 0)
        sent = report.get("requests_sent", 0)
        total = report.get("activity_total", requested)
        if report.get("cancelled"):
            heading = f"已停止：完成 {completed}/{requested} 轮 · 已发送 {sent} 条 · 未重试"
        elif report.get("ok"):
            heading = f"发送完成：{completed}/{requested} 轮 · 共 {sent} 条 · 未重试"
        else:
            heading = f"已停止：完成 {completed}/{requested} 轮 · 已发送 {sent}/{total} 条 · 未重试"
        self._add(heading, size=13, bold=True, pady=(2, 8))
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
        self._primary(row, "完成", self._reset_to_start)
        self._secondary(row, "保存脱敏诊断…", self._save_diagnostics, left=10)
        self._add(
            "奖励由服务器决定，不保证未来可用或可重复领取。点“完成”会清除内存中的会话与签名材料。",
            size=9, fg=COLORS["muted"], pady=(6, 0),
        )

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
        self._secondary(row, "结束并清除会话", self._reset_to_start, left=10)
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
            "hosts 已还原、临时 CA 已移除、本地中继已停止；会话 token 只在内存中。",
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
        if self.busy or self.token is None or self.keyblock is None:
            return
        try:
            passes, interval = gm.parse_send_plan(self.passes_var.get(), self.pass_interval_var.get())
            mix_id = self._selected_reward_mix_id()
            activity_id = activity_for_reward_mix(mix_id)
        except ValueError as exc:
            messagebox.showwarning("发送设置无效", str(exc), parent=self.root)
            return
        label = REWARD_LABELS[mix_id]
        medal_note = (
            "（注意：奖章的两个 mixId 来自同一个活动；选其中任意一项都只发送一次活动 170839374，响应仍会同时包含可用奖章与累计总数两项。）\n\n"
            if mix_id in (MEDALS_AVAILABLE_MIX_ID, MEDALS_TOTAL_MIX_ID) else ""
        )
        max_requests = passes
        if passes == 1:
            message = (
                "本次只发送所选的一种奖励，每轮仅 1 条签名 POST：\n"
                f"{label}\n"
                f"对应活动：{activity_id}；不会同时发送另外两个活动。\n\n" + medal_note +
                "• 仅限你自己的测试账号；可能违反游戏服务条款并带来账号风险\n"
                "• 遇到首个失败、空奖励或 HTTP 429 立即停止\n"
                "• 不重试、不并发\n"
                "• 奖励由服务器决定\n\n"
                "确认现在发送这一条吗？"
            )
            title = "确认发送一次（仅 1 条）"
        else:
            cooldown_seconds = max(0.0, (passes - 1) * interval)
            pace_warning = ""
            if interval < DEFAULT_PASS_INTERVAL_SECONDS:
                pace_warning = (
                    f"• 注意：当前冷却低于实测安全默认 {DEFAULT_PASS_INTERVAL_SECONDS:g} 秒，"
                    "更容易触发 HTTP 429（触发后会立即停止）\n"
                )
            message = (
                f"将复用同一会话连续发送 {passes} 轮，每轮只发送所选的一种奖励：\n"
                f"{label}\n"
                f"对应活动：{activity_id}；每轮仅 1 条签名 POST，最多 {max_requests} 条，不会同时发送另外两个活动。\n\n" + medal_note +
                f"• 每轮只请求活动 {activity_id}；每条重新生成随机字段并重新签名\n"
                f"• 每轮成功后等待 {interval:g} 秒再开始下一轮；轮间冷却合计至少 {cooldown_seconds:g} 秒（不含请求耗时）\n"
                "• 遇到首个失败、空奖励或 HTTP 429 立即停止全部后续轮次\n"
                "• 不自动重试、不并发；只有开始下一轮前可以停止\n"
                + pace_warning +
                "• 仅限你自己的测试账号；可能违反游戏服务条款并带来账号风险\n"
                "• 奖励由服务器决定；不保证可以重复领取\n\n"
                f"确认现在发送这 {passes} 轮（最多 {max_requests} 条）吗？"
            )
            title = f"确认连续发送 {passes} 轮"
        confirmed = messagebox.askyesno(
            title=title, message=message, icon="warning",
            default="no", parent=self.root,
        )
        if not confirmed:
            return
        self._start_sending()

    def _start_sending(self) -> None:
        if self.busy or self.token is None or self.keyblock is None:
            return
        try:
            passes, interval = gm.parse_send_plan(self.passes_var.get(), self.pass_interval_var.get())
            mix_id = self._selected_reward_mix_id()
            activity_id = activity_for_reward_mix(mix_id)
        except ValueError as exc:
            messagebox.showwarning("发送设置无效", str(exc), parent=self.root)
            return
        token = self.token
        keyblock = self.keyblock
        self.report = None
        self.send_error = None
        self.error_view = None
        self.send_passes_requested = passes
        self.send_reward_mix_id = mix_id
        self.send_cancel_event = threading.Event()
        cancel_event = self.send_cancel_event
        self.phase = "sending"
        self._add_diag(
            f"[ui] user confirmed {passes} pass(es), pass_interval={interval:g}s, "
            f"reward_mix_id={mix_id}, activity_id={activity_id}"
        )
        self._render()

        def work(op: int) -> dict:
            return redeem_passes(
                token=token, keyblock=keyblock, timeout=REQUEST_TIMEOUT,
                delay=DEFAULT_DELAY_SECONDS, passes=passes, pass_interval=interval,
                reward_mix_id=mix_id, cancel_event=cancel_event,
            )

        self._launch("send", work)

    def _cancel_sending(self) -> None:
        if self.active_kind != "send" or self.send_cancel_event is None:
            return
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
            "当前一轮会完成并记录；不会开始下一轮，也不会自动重试。",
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
            f"{report.get('passes_requested')} sent={report.get('requests_sent')}/{report.get('activity_total')} "
            f"reward_mix_id={report.get('reward_mix_id')} rate_limited={report.get('rate_limited')} "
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
        self.reward_choice_var.set(DEFAULT_REWARD_LABEL)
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
        return gm.build_diagnostics(
            version=__version__, status=self.system_status, phase=self.phase, events=self.events,
            report=self.report, messages=self.diag_lines, token=self.token,
            capture_outcome=self.capture_outcome, capture_error=self.capture_error,
            cleanup_error=self.cleanup_error,
        )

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
                    "当前一轮完成后将自动关闭窗口；不会开始下一轮，也不会自动重试。",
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
