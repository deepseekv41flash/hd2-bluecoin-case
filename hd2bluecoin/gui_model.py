"""Pure, Tk-free logic for the thin GUI.

Keeping system inspection, error translation, signing-material loading and
diagnostics sanitization here makes them unit-testable without a display and
keeps ``gui.py`` focused on widgets and worker-thread coordination.
"""

from __future__ import annotations

import os
import math
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .capture import CaptureError, CaptureEvent, capture_home
from .constants import API_HOST
from .hostsfile import active_api_mappings, decode_hosts, system_hosts_path
from .keyblock import KeyblockError, extract_legacy_keyblock, find_game_exe
from .client import MAX_PASSES, MAX_BATCH_SIZE, DEFAULT_BATCH_SIZE, DEFAULT_BATCH_COUNT, DEFAULT_BATCH_COOLDOWN_SECONDS

CAPTURE_CA_SUBJECT = "HD2 BlueCoin Case Local Capture CA"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass(frozen=True)
class SystemStatus:
    """Read-only preflight summary shown at the top of the window."""

    level: str  # ready | needs_cleanup | blocked
    headline: str
    detail: str
    can_capture: bool
    needs_cleanup: bool = False
    ca_present: bool | None = None


def ready_status(headline: str = "就绪 · hosts 正常 · 未发现临时 CA", detail: str | None = None) -> SystemStatus:
    return SystemStatus(
        "ready",
        headline,
        detail or "系统 hosts 没有冲突映射，根存储里没有本工具的临时证书。可以开始抓取。",
        True,
        False,
        False,
    )


def detect_capture_ca() -> bool | None:
    """Read-only check of the Windows Root store for our own CA subject.

    Returns True/False, or None when the store cannot be inspected on this
    platform or certutil is unavailable.  Never installs/removes anything.
    """
    if os.name != "nt":
        return None
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    certutil = Path(root) / "System32" / "certutil.exe"
    try:
        proc = subprocess.run(
            [str(certutil), "-store", "Root"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=20, creationflags=CREATE_NO_WINDOW, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    text = proc.stdout.decode("mbcs" if os.name == "nt" else "utf-8", "replace")
    return CAPTURE_CA_SUBJECT in text


def inspect_system_status() -> SystemStatus:
    """Inspect leftover capture state, hosts mappings and our CA trust (read only)."""
    state_present = (capture_home() / "state.json").exists()
    try:
        hosts_text = decode_hosts(system_hosts_path().read_bytes())
    except OSError as exc:
        return SystemStatus(
            "blocked", "无法读取系统 hosts 文件",
            f"不能确认网络状态是否干净（{type(exc).__name__}）。请检查权限后点击“重新检查状态”。",
            False, False, None,
        )
    active = active_api_mappings(hosts_text, API_HOST)
    ca_present = detect_capture_ca()
    if state_present:
        return SystemStatus(
            "needs_cleanup", "检测到上次抓取的遗留状态",
            "上次抓取没有正常收尾。请点击“清理残留”完成 hosts 与临时 CA 的恢复；在清理完成前不会开始新的抓取。",
            False, True, ca_present,
        )
    if active:
        return SystemStatus(
            "blocked", "hosts 已被其他映射占用",
            "系统 hosts 里已有一个指向游戏 API 的映射，但它不属于本工具当前可验证的状态（可能来自其他代理、加速器或抓包工具）。请先关闭相关程序并恢复 hosts，再点击“重新检查状态”。",
            False, False, ca_present,
        )
    if ca_present:
        return SystemStatus(
            "blocked", "检测到遗留的临时根证书",
            f"系统“受信任的根证书颁发机构”中仍有名为 “{CAPTURE_CA_SUBJECT}” 的证书，但没有本工具的恢复状态。请打开 certlm.msc，在“受信任的根证书颁发机构 → 证书”中删除它，然后重新检查。",
            False, False, ca_present,
        )
    if ca_present is None:
        return SystemStatus(
            "ready", "就绪 · hosts 正常",
            "未能核查系统根证书（certutil 不可用或检查失败）；hosts 没有冲突映射，可以继续。",
            True, False, None,
        )
    return ready_status()


class GameNotFoundError(RuntimeError):
    """Automatic Steam discovery could not find helldivers2.exe."""


def load_signing_material(exe_path: str | Path | None = None) -> tuple[bytes, Path]:
    """Load the 512-byte signing block from the local game exe (read only)."""
    if exe_path is None:
        exe = find_game_exe()
        if exe is None:
            raise GameNotFoundError("automatic Steam discovery did not find helldivers2.exe")
    else:
        exe = Path(exe_path)
        if not exe.is_file():
            raise GameNotFoundError(f"selected game exe does not exist: {exe}")
    return extract_legacy_keyblock(exe), exe


def request_steam_launch() -> None:
    """Ask Steam to launch Helldivers 2 (same URI as CLI --launch-game)."""
    if not hasattr(os, "startfile"):
        raise RuntimeError("Steam launch is only supported on Windows")
    os.startfile("steam://rungameid/553850")  # type: ignore[attr-defined]


# code -> (headline, actionable detail).  Deliberately no tracebacks or raw
# command lines in the main UI; the diagnostics panel keeps technical detail.
CAPTURE_ERROR_GUIDE: dict[str, tuple[str, str]] = {
    "not_windows": (
        "仅支持 Windows", "内置抓包与抓取后恢复只支持 Windows 10/11 x64。",
    ),
    "invalid_timeout": (
        "抓取等待时间无效", "等待时间需要在 5 到 1800 秒之间；在界面流程中应使用默认值。",
    ),
    "hosts_read_failed": (
        "无法读取系统 hosts 文件", "请检查 hosts 文件权限，或安全软件是否锁定了它；然后重试。",
    ),
    "external_api_mapping": (
        "hosts 里有一个无法自动处理的映射",
        "系统 hosts 中已有指向游戏 API 的映射，但没有本工具当前可验证的恢复状态。请先关闭其他代理/加速器/抓包工具，并恢复 hosts；若它是本工具之前留下但状态丢失，可手动删除带 `# hd2-bluecoin-case` 的行，并删除名为 “HD2 BlueCoin Case Local Capture CA”的受信任根证书，然后重试。",
    ),
    "origin_resolve_failed": (
        "无法解析游戏 API 的真实地址", "请检查网络连接、DNS 与代理设置，然后重试；本次没有修改 hosts。",
    ),
    "local_route_failed": (
        "无法确定本机的抓包监听地址",
        "无法找到到游戏 API 的有效本机 IPv4 路由。请检查网络连接后重试；本次没有修改 hosts。",
    ),
    "certificate_prepare_failed": (
        "无法生成本次的临时证书", "请检查磁盘空间与安全软件；本次没有修改 hosts 或系统根证书。",
    ),
    "services_start_failed": (
        "无法启动本地抓包服务",
        "通常是 443 端口或本地 CRL 端口已被占用，或当前网络地址不可用。请关闭其他代理、加速器、抓包工具后重试；本次临时 hosts 映射与 CA 信任已回滚（便携版为当前程序添加的最小防火墙放行规则会保留）。",
    ),
    "arm_not_authorized": (
        "未获得管理员授权",
        "UAC 提示被取消或管理员助手没有启动。若助手未启动且 hosts 仍干净，不会再次弹出清理 UAC；现在系统处于干净/已恢复状态，可以重新抓取并允许 UAC。",
    ),
    "arm_failed": (
        "临时修改 hosts / 证书失败",
        "管理员助手未能完成临时映射，已尝试回滚。请重试；若反复失败，可展开“诊断”查看脱敏日志，或点击“清理残留”。",
    ),
    "hosts_cleanup_failed": (
        "hosts 恢复未完成，中继仍在运行",
        "为避免游戏网络中断，中继会保持运行直到 hosts 被确认恢复。请点击“清理残留”或“重试清理”；在 hosts 验证干净前不要强制结束程序。",
    ),
    "certificate_cleanup_failed": (
        "临时根证书移除未通过验证",
        "hosts 已恢复、中继已停止，但临时 CA 仍可能在根存储中。请点击“重试清理”；若仍失败，请检查安全软件是否拦截证书存储修改。",
    ),
    "timeout": (
        "等待超时，未取得会话",
        "已自动恢复 hosts 与临时证书。游戏已有的连接不会热切换到中继：请完全退出游戏后重新抓取，等界面显示“已就绪”再重新启动游戏并登录测试账号。",
    ),
    "cancelled": (
        "已取消，系统已恢复原状", "抓取在安全节点取消；hosts 与临时证书已按顺序恢复。可以随时重新开始。",
    ),
    "capture_failed": (
        "抓取失败", "请展开“诊断”查看脱敏日志；如果系统可能仍有临时修改，请点击“清理残留”确认恢复。",
    ),
}


def explain_capture_error(exc: CaptureError) -> tuple[str, str]:
    code = getattr(exc, "code", "capture_failed") or "capture_failed"
    headline, detail = CAPTURE_ERROR_GUIDE.get(code, CAPTURE_ERROR_GUIDE["capture_failed"])
    if getattr(exc, "cleanup_complete", None) is False and code not in (
        "hosts_cleanup_failed", "certificate_cleanup_failed",
    ):
        detail += "\n\n清理尚未完成：请点击“清理残留”重试，不要强制退出程序。"
    return headline, detail


def explain_preview_error(exc: BaseException) -> tuple[str, str]:
    if isinstance(exc, GameNotFoundError):
        return (
            "没有自动找到游戏主程序",
            "没有定位到《HELLDIVERS 2》的 helldivers2.exe。请确认游戏已通过 Steam 安装，或点击下方按钮手动选择游戏目录中的 bin\\helldivers2.exe。",
        )
    if isinstance(exc, KeyblockError):
        text = str(exc)
        if "not mapped" in text:
            return (
                "当前游戏版本与已验证的签名布局不一致",
                "这个 exe 里找不到本版本已验证的 legacy 签名材料（布局基准为 build 47662）。游戏可能已经更新：本版本尚未适配，请不要发送请求或反复重试，等待本工具更新。如果只是自动定位到了错误的 exe，可手动重新选择游戏主程序。",
            )
        if "PE32+" in text or "not a PE file" in text or "missing PE signature" in text:
            return (
                "所选文件不是 64 位游戏主程序",
                "请选择《HELLDIVERS 2》安装目录下 bin\\helldivers2.exe，而不是启动器或其他程序。",
            )
        return (
            "无法从游戏 exe 读取签名材料",
            f"未能解出本机签名材料：{text[:200]}。请确认文件完整且未被安全软件拦截；这一步只读取本机文件、不会联网。",
        )
    if isinstance(exc, OSError):
        return (
            "无法读取游戏 exe",
            f"读取文件失败：{type(exc).__name__}: {exc}"[:300],
        )
    return (
        "无法准备预演",
        f"出现未预期的问题：{type(exc).__name__}: {exc}"[:300],
    )


def explain_send_error(exc: BaseException) -> tuple[str, str]:
    return (
        "发送过程意外中止",
        "本工具没有自动再次请求。请检查网络与连接状态；若已经发出过请求，不要立即再次发送。可保存脱敏诊断；若 token 尚未被服务器明确拒绝，可保留当前会话返回预演，核对设置后再决定是否发送，无需重新抓取。若怀疑登录已失效，请结束会话后重新抓取。",
    )


def parse_send_plan(passes_text: object, interval_text: object) -> tuple[int, float]:
    """Parse and bound the GUI's repeat settings without touching the network."""
    try:
        passes = int(str(passes_text).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"轮数必须是 1 到 {MAX_PASSES} 的整数。") from exc
    if not (1 <= passes <= MAX_PASSES):
        raise ValueError(f"轮数必须是 1 到 {MAX_PASSES} 的整数。")
    try:
        interval = float(str(interval_text).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("轮间冷却必须是 0 到 300 秒之间的数字。") from exc
    if not math.isfinite(interval) or not (0 <= interval <= 300):
        raise ValueError("轮间冷却必须是 0 到 300 秒之间的数字。")
    return passes, interval


def parse_mode_send_plan(
    mode_label: object, passes_text: object, interval_text: object,
    batch_size_text: object, batch_count_text: object, batch_cooldown_text: object,
) -> dict:
    """Validate only the active mode's base parameters; derive burst total rounds."""
    from .gui import SEND_MODE_OPTIONS

    mapping = {label: key for key, label in SEND_MODE_OPTIONS}
    key = mapping.get(str(mode_label), str(mode_label))
    if key not in mapping.values():
        raise ValueError("请选择有效的发送模式。")
    if key == "steady":
        passes, interval = parse_send_plan(passes_text, interval_text)
        return {"mode": key, "passes": passes, "pass_interval": interval,
                "batch_size": None, "batch_count": None, "batch_cooldown": None}
    try:
        batch_size = int(str(batch_size_text).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"每批条数必须是 1 到 {MAX_BATCH_SIZE} 的整数。") from exc
    if not (1 <= batch_size <= MAX_BATCH_SIZE):
        raise ValueError(f"每批条数必须是 1 到 {MAX_BATCH_SIZE} 的整数。")
    try:
        batch_count = int(str(batch_count_text).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"批次数必须是 1 到 {MAX_PASSES} 的整数。") from exc
    if not (1 <= batch_count <= MAX_PASSES):
        raise ValueError(f"批次数必须是 1 到 {MAX_PASSES} 的整数。")
    total_passes = batch_size * batch_count
    if total_passes > MAX_PASSES:
        raise ValueError(f"每批条数 × 批次数不能超过 {MAX_PASSES} 轮（当前 {batch_size} × {batch_count} = {total_passes}）。")
    try:
        batch_cooldown = float(str(batch_cooldown_text).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("批后冷却必须是 0 到 300 秒之间的数字。") from exc
    if not math.isfinite(batch_cooldown) or not (0 <= batch_cooldown <= 300):
        raise ValueError("批后冷却必须是 0 到 300 秒之间的数字。")
    return {"mode": key, "passes": total_passes, "pass_interval": None,
            "batch_size": batch_size, "batch_count": batch_count, "batch_cooldown": batch_cooldown}


def activity_failure_hint(item: dict) -> str:
    """Translate one non-rewarded activity result into an actionable hint."""
    status = item.get("status")
    hash_status = item.get("hash_status")
    accepted = bool(item.get("accepted"))
    if item.get("network_error"):
        return "网络/TLS 错误，未取得服务器回执。请检查网络后重新开始；不要立即重复发送。"
    if status == 429:
        hint = "触发限流（HTTP 429）。若这是最终结果，说明有界自动等待重试额度已用尽或上限设为0；默认会等待约65秒再重试该待完成轮。其他失败不会重试。"
        if item.get("retry_after"):
            hint += f" 服务器 Retry-After：{item['retry_after']}。"
        return hint
    if status == 401:
        return "会话已过期或已退出登录（HTTP 401）。请重新抓取一次新会话；不要重复使用旧会话。"
    if status == 422:
        if hash_status == "SignatureInvalid":
            return "服务器拒绝签名（HTTP 422 / SignatureInvalid）。游戏可能已更新，或签名材料/时钟不匹配；本版本暂无对策，请不要反复发送。"
        return "服务器拒绝了请求（HTTP 422）。请停止发送并检查游戏是否已更新。"
    if status == 404:
        return "活动不存在或已下线（HTTP 404）。不要再尝试该活动。"
    if status == 200 and not accepted:
        return f"HTTP 200 但签名未被确认（HashStatus={hash_status or '缺失'}）。已停止，不补发。"
    if accepted and not item.get("rewarded"):
        return "请求已通过签名验证，但响应没有奖励项（活动可能已结束或奖励已发完）。已停止，不补发。"
    if isinstance(status, int) and status != 200:
        return f"服务器返回 HTTP {status}。可能遇到限流、风控或业务拒绝；已停止，不重试。"
    return "未取得奖励；已停止，不重试。"


def describe_stopped_reason(report: dict) -> str:
    """Summarize the stop reason and pass aggregate from a redeem report."""
    reasons = {"not_accepted": "未通过签名验证", "no_rewards": "请求被接受但没有奖励", "rate_limited": "达到429自动等待重试上限"}
    reason = report.get("stopped_reason")
    items = report.get("activities") or []
    passes_requested = int(report.get("passes_requested", 1) or 1)
    passes_completed = int(report.get("passes_completed", 0 if reason else passes_requested) or 0)
    if not reason:
        note = (
            f"期间遇到 HTTP 429 共 {report.get('rate_limit_events', 0)} 次，已等待重试 {report.get('rate_limit_waits', 0)} 次后完成。"
            if report.get("rate_limited") else ""
        )
        if passes_requested > 1:
            return (
                f"计划的 {passes_requested} 轮全部完成，所有请求最终均被服务器接受并返回奖励。" + note +
                "奖励由服务器决定，不保证未来可用或可重复领取。"
            )
        target = int(report.get("activity_total") or 1)
        return f"本次计划所需的 {target} 条请求最终均被服务器接受并返回奖励。" + note + "奖励由服务器决定，不保证未来可用或重复领取。"
    last = items[-1] if items else None
    reason_label = reasons.get(str(reason), str(reason))
    if reason == "rate_limited" or report.get("rate_limit_exhausted") or (isinstance(last, dict) and last.get("status") == 429):
        reason_label = "触发服务器限流（HTTP 429）"
    elif reason == "cancelled":
        reason_label = "已按请求停止后续轮次"
    base = "已停止：" + reason_label + "。剩余请求不会自动发送。"
    if report.get("rate_limited"):
        base += f"本次期间 HTTP 429 共 {report.get('rate_limit_events', 0)} 次，完成自动等待重试 {report.get('rate_limit_waits', 0)} 次。"
    if passes_requested > 1:
        base = f"已完成 {passes_completed}/{passes_requested} 轮。" + base + " 后续轮次已停止。"
    if isinstance(last, dict) and reason != "cancelled":
        base += "\n第 " + str(len(items)) + " 条（activityId32 " + str(last.get("activity_id")) + "）：" + activity_failure_hint(last)
    return base


def sanitize_report(report: dict | None, *, token: str | None = None) -> dict | None:
    """Whitelist only non-sensitive report fields for diagnostics export.

    Drops X-Signature, ct, request payload/body hashes, response hashes/bytes,
    raw response content and UA material.  Only status, booleans, numeric
    rewards, timing and sanitized error fields remain.
    """
    if not isinstance(report, dict):
        return None
    out: dict[str, Any] = {
        "ok": bool(report.get("ok")),
        "host": report.get("host"),
        "path": report.get("path"),
        "method": report.get("method"),
        "key_id": report.get("key_id"),
        "keyblock_bytes": report.get("keyblock_bytes"),
        "activity_total": report.get("activity_total"),
        "requests_sent": report.get("requests_sent"),
        "stopped_reason": report.get("stopped_reason"),
        "passes_requested": report.get("passes_requested", 1),
        "passes_completed": report.get("passes_completed"),
        "pass_interval_seconds": report.get("pass_interval_seconds"),
        "reward_mix_id": report.get("reward_mix_id"),
        "rate_limited": bool(report.get("rate_limited", False)),
        "rate_limit_exhausted": bool(report.get("rate_limit_exhausted", False)),
        "rate_limit_events": report.get("rate_limit_events"),
        "rate_limit_waits": report.get("rate_limit_waits"),
        "rate_limit_cooldown_seconds": report.get("rate_limit_cooldown_seconds"),
        "max_rate_limit_retries": report.get("max_rate_limit_retries"),
        "send_mode": report.get("send_mode"), "batch_size": report.get("batch_size"),
        "batch_count": report.get("batch_count"),
        "batch_cooldown_seconds": report.get("batch_cooldown_seconds"),
        "requests_succeeded": report.get("requests_succeeded"),
        "cancelled": bool(report.get("cancelled", False)),
        "activities": [],
    }
    for item in report.get("activities") or []:
        if not isinstance(item, dict):
            continue
        entry: dict[str, Any] = {
            "activity_id": item.get("activity_id"),
            "pass_index": item.get("pass_index", 1),
            "attempt": item.get("attempt", 1),
            "status": item.get("status"),
            "hash_status": item.get("hash_status"),
            "accepted": item.get("accepted"),
            "rewarded": item.get("rewarded"),
            "elapsed_seconds": item.get("elapsed_seconds"),
            "rewards": [],
        }
        if item.get("retry_after") is not None:
            entry["retry_after"] = scrub_text(str(item["retry_after"]), token=token)[:80]
        for reward in item.get("rewards") or []:
            if isinstance(reward, dict):
                entry["rewards"].append({"mixId": reward.get("mixId"), "amount": reward.get("amount")})
        if item.get("network_error"):
            entry["network_error"] = scrub_text(str(item["network_error"]), token=token)
        if isinstance(item.get("error_fields"), dict):
            entry["error_fields"] = {
                str(k): scrub_text(str(v), token=token) if isinstance(v, str) else v
                for k, v in item["error_fields"].items()
            }
        out["activities"].append(entry)
    return out


_UUID_RE = re.compile(r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_AUTH_RE = re.compile(r"(?i)(authorization\s*:\s*session\s+)\S+")
_USERPROFILE_RE = re.compile(r"(?i)\b[A-Z]:\\Users\\[^\\\s]+")
_IPV4_RE = re.compile(r"(?<![\d.])(?!127\.0\.0\.1(?:[^\d.]|$))(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")


def scrub_text(text: str, *, token: str | None = None) -> str:
    """Remove obvious secrets and machine-specific bits from diagnostic text."""
    value = str(text)
    if token:
        value = value.replace(token, "<redacted-session>")
    value = _AUTH_RE.sub(r"\1<redacted>", value)
    value = _UUID_RE.sub("<uuid>", value)
    value = _USERPROFILE_RE.sub("<USERPROFILE>", value)
    value = _IPV4_RE.sub("<ip>", value)
    return value


def build_diagnostics(
    *,
    version: str,
    status: SystemStatus,
    phase: str,
    events: list[CaptureEvent],
    report: dict | None,
    messages: list[str],
    token: str | None = None,
    capture_outcome: dict | None = None,
    capture_error: CaptureError | None = None,
    cleanup_error: CaptureError | None = None,
) -> dict:
    """Build a shareable sanitized JSON diagnostic snapshot."""
    data: dict[str, Any] = {
        "schema": "hd2bluecoin-diagnostics-v1",
        "app_version": version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "phase": phase,
        "system": {
            "level": status.level,
            "headline": scrub_text(status.headline, token=token),
            "detail": scrub_text(status.detail, token=token),
            "can_capture": status.can_capture,
            "needs_cleanup": status.needs_cleanup,
            "ca_present": status.ca_present,
        },
        "capture": {
            "outcome": capture_outcome,
            "error": None,
        },
        "cleanup_error": None,
        "events": [],
        "report": sanitize_report(report, token=token),
        "messages": [scrub_text(m, token=token) for m in messages[-400:]],
    }
    if capture_error is not None:
        err = capture_error.to_dict()
        data["capture"]["error"] = {
            key: value for key, value in err.items() if value is not None or key in ("hosts_clean", "cert_removed", "cleanup_complete")
        }
        data["capture"]["error"]["message"] = scrub_text(str(data["capture"]["error"].get("message", "")), token=token)
    if cleanup_error is not None:
        err = cleanup_error.to_dict()
        data["cleanup_error"] = dict(err)
        data["cleanup_error"]["message"] = scrub_text(str(err.get("message", "")), token=token)
    for event in events:
        safe_data = {
            key: event.data[key] for key in (
                "code", "error_phase", "hosts_clean", "cert_removed", "cleanup_complete",
                "timeout", "elapsed_seconds", "length", "drain_complete", "drain_seconds",
                "drain_force_closed", "drain_graceful_closed",
            ) if key in event.data
        }
        data["events"].append({
            "phase": event.phase,
            "message": scrub_text(event.message, token=token),
            "data": safe_data,
        })
    return data
