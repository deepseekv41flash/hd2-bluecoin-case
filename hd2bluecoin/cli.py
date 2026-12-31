"""Command-line entry point for the GPLv3 ActivityV2 application case."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .capture import CaptureError, DEFAULT_DRAIN_SECONDS, capture_token, cleanup_stale_capture, write_token_file
from .certs import CertificateError
from .client import (
    DEFAULT_DELAY_SECONDS,
    DEFAULT_PASS_INTERVAL_SECONDS,
    DEFAULT_BATCH_SIZE, DEFAULT_BATCH_COUNT, DEFAULT_BATCH_COOLDOWN_SECONDS, DEFAULT_MAX_RATE_LIMIT_RETRIES,
    DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS,
    DEFAULT_REWARD_MIX_ID,
    HOST,
    SELECTABLE_REWARD_MIX_IDS,
    LEGACY_KEY_ID,
    LEGACY_UA,
    MAX_PASSES,
    MAX_BATCH_SIZE,
    ClientError,
    activity_for_reward_mix,
    read_session_token,
    redeem_passes,
    probe_token,
    token_sha8,
    validate_run_inputs,
    validate_send_policy,
)
from .elevation import ElevationError
from .paths import default_token_file
from . import runtime
from .keyblock import (
    KeyblockError,
    extract_legacy_keyblock,
    find_game_exe,
    load_keyblock_file,
)
from .signing import SigningError
from . import token_store


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="hd2-bluecoin",
        description="GPLv3 ActivityV2 reward client — an application case for hd2-signature-lab",
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser(
        "redeem",
        help="send one selected reward mixId per pass (dry-run unless --confirm-send)",
        description=(
            "Sequential passes using the same captured session token. Each pass sends exactly ONE signed POST "
            "for the activity selected by --mix-id; it does not send the other reward types. --passes requests "
            f"up to {MAX_PASSES} passes. HTTP 429 waits and retries the pending pass a bounded number of times; other failures stop. "
            "steady mode spaces passes; burst mode sends small batches then a measured long cooldown. No concurrency, no Mission/end."
        ),
    )
    token_source = p.add_mutually_exclusive_group(required=True)
    token_source.add_argument("--token-file", help="private file containing only the current session UUID")
    token_source.add_argument("--saved-token", action="store_true", help="load the DPAPI-encrypted local vault and probe liveness before any send")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--exe", help="your helldivers2.exe (auto-detected via Steam if omitted)")
    source.add_argument("--keyblock-file", help="explicit 512-byte block, e.g. a research-lab candidate")
    p.add_argument("--ua", default=LEGACY_UA, help="User-Agent to sign with (default: verified legacy UA)")
    p.add_argument("--key-id", default=LEGACY_KEY_ID, help="Key_ID to sign with (default: legacy t8w6)")
    p.add_argument("--out", help="optional path for the sanitized JSON run report; keep it outside the repo")
    p.add_argument("--timeout", type=float, default=20.0, help="per-request timeout seconds (default 20)")
    p.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS, help="pause within a multi-request pass (single selected reward sends no intra-pass delay; accepted for compatibility)")
    p.add_argument("--passes", type=int, default=None, help=f"steady-only rounds with the same token (1..{MAX_PASSES}, default 1); one POST per pass; omitted in burst")
    p.add_argument(
        "--mix-id", "--reward-mix-id", dest="mix_id", type=int, choices=SELECTABLE_REWARD_MIX_IDS,
        default=DEFAULT_REWARD_MIX_ID, metavar="MIX_ID",
        help=(
            "reward choice for each pass: 2254107389 Super Credits (default), "
            "1276729503 Medals (the same response also reports 2398121714 as the cumulative-total counter), "
            "3608481516 Requisition"
        ),
    )
    p.add_argument(
        "--pass-interval", type=float, default=None,
        help="steady-only pause after a rewarded pass (0..300s, default 25s); rejected in burst",
    )
    p.add_argument("--confirm-send", action="store_true", help="actually send the explicitly requested passes")
    p.add_argument("--send-mode", choices=("steady", "burst"), default="steady", help="steady: one pass spaced by pass-interval; burst: short consecutive batches followed by a long measured cooldown")
    p.add_argument("--batch-size", type=int, default=None, help=f"burst-only passes per batch (1..{MAX_BATCH_SIZE}, default 8, below observed 9-success boundary)")
    p.add_argument("--batch-count", type=int, default=None, help=f"burst-only number of full batches (1..{MAX_PASSES}, default 1); total rounds = batch-size x batch-count <= {MAX_PASSES}")
    p.add_argument("--batch-cooldown", type=float, default=None, help="burst-only seconds after each full batch before the next (default 65)")
    p.add_argument("--rate-limit-cooldown", type=float, default=DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS, help="seconds to wait after HTTP 429 before retrying the pending pass (default 65)")
    p.add_argument("--max-rate-limit-retries", type=int, default=DEFAULT_MAX_RATE_LIMIT_RETRIES, help="bounded auto-waits after HTTP 429 per run (0..10, default 3; 0 restores immediate stop)")
    p.add_argument("--json", action="store_true", help="print machine-readable sanitized JSON")

    cap = sub.add_parser(
        "capture",
        help="built-in local TLS capture: obtain the current session token from your own game traffic",
        description=(
            "Asks UAC to prepare the run before listening: a frozen exe first allows only itself "
            "inbound TCP 443 (the narrow rule is kept), then maps the API host locally and trusts "
            "an ephemeral CA. Starts the local CA/CRL and TLS relay, waits for a Stingray "
            "Authorization session UUID, then restores hosts and removes the CA before returning. "
            "No research repository or external toolkit is required."
        ),
    )
    cap.add_argument(
        "--out", default=str(default_token_file()),
        help="private output file for the captured 36-char session UUID (default outside repos under LOCALAPPDATA)",
    )
    cap.add_argument("--timeout", type=float, default=180.0, help="seconds to wait for game traffic (5..1800)")
    cap.add_argument("--launch-game", action="store_true", help="also request Steam to launch Helldivers 2")
    cap.add_argument("--listen-ip", help="explicit non-loopback local IPv4 to bind (default: route address)")
    cap.add_argument("--crl-port", type=int, help="explicit loopback CRL port (default: auto from 8080/18080/...)")
    cap.add_argument("--save-token", action="store_true", help="also save the captured token in the per-user DPAPI-encrypted vault for later probe/reuse")
    tok = sub.add_parser("token", help="manage the optional DPAPI-encrypted local session-token vault")
    tok.add_argument("action", choices=("save", "probe", "delete", "status"))
    tok.add_argument("--token-file", help="plaintext token to import with action=save")
    tok.add_argument("--exe", help="helldivers2.exe for signed probe (auto-detected if omitted)")
    tok.add_argument("--keyblock-file", help="explicit keyblock for signed probe")
    tok.add_argument("--timeout", type=float, default=20.0)
    tok.add_argument("--json", action="store_true")
    sub.add_parser("cleanup", help="restore hosts/local CA from an interrupted capture; keep firewall rules")
    return ap


def _resolve_keyblock(args) -> bytes:
    if args.keyblock_file:
        return load_keyblock_file(args.keyblock_file)
    if args.exe:
        return extract_legacy_keyblock(args.exe)
    exe = find_game_exe()
    if exe is None:
        raise KeyblockError(
            "could not auto-detect helldivers2.exe; pass --exe <path>, --keyblock-file <path>, "
            "or set HD2_EXE"
        )
    return extract_legacy_keyblock(exe)


def _write_report(report: dict, path: str | Path) -> Path:
    fp = Path(path)
    fp.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(fp.parent, 0o700)
    except OSError:
        pass
    fp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(fp, 0o600)
    except OSError:
        pass
    return fp


def _print_plan(plan: dict) -> None:
    if plan.get("saved_token_probe"):
        print("mode       : DRY-RUN (liveness probe only; no reward request sent)")
    else:
        print("mode       : DRY-RUN (no network connection)")
    print(f"request    : {plan['method']} https://{plan['host']}{plan['path']}")
    print(f"token      : {plan['token_masked']}")
    print(f"key_id     : {plan['key_id']}")
    print(f"UA         : {plan['ua']}")
    print(f"keyblock   : {plan['keyblock_bytes']} bytes loaded (value not displayed)")
    print(f"reward     : selected mixId {plan.get('reward_mix_id')} (one reward type per pass)")
    print(f"activities : {len(plan['activities'])} -> " + ", ".join(str(x) for x in plan["activities"]))
    if plan.get('send_mode') == 'burst':
        print(f"send mode  : burst; batch_size={plan.get('batch_size')}, batch_count={plan.get('batch_count')}, batch_cooldown={plan.get('batch_cooldown_seconds'):g}s (total rounds = batch_size × batch_count = {plan.get('passes_requested')}; no intra-batch pause)")
    else:
        print(f"send mode  : steady; cooldown between rewarded passes: {plan['pass_interval_seconds']:g}s")
    if plan.get("max_rate_limit_retries", 0) == 0:
        print("429 policy : immediate stop (max 0 waits/run)")
    else:
        print(f"429 policy : wait {plan.get('rate_limit_cooldown_seconds'):g}s and retry pending pass, max {plan.get('max_rate_limit_retries')} waits/run")
    for index, activity_id in enumerate(plan["activities"], 1):
        print(f"  [{index}] POST {plan['path']}  activityId32={activity_id}")
    print(
        f"This plan targets {plan['max_requests']} rewarded requests across {plan['passes_requested']} pass(es). "
        "Only HTTP 429 may be waited on and retried (bounded); other failures stop immediately."
    )
    print("DRY-RUN: nothing was sent. Add --confirm-send to perform this plan.")


def _print_report(report: dict) -> None:
    print(f"host/path  : {report['method']} https://{report['host']}{report['path']}")
    print(f"token      : {report['token_masked']}")
    if report.get("reward_mix_id") is not None:
        print(f"reward     : selected mixId {report['reward_mix_id']} (one reward type per pass)")
    print(
        f"passes     : {report.get('passes_completed', 1 if report.get('ok') else 0)}/"
        f"{report.get('passes_requested', 1)} completed"
    )
    succeeded = report.get("requests_succeeded")
    if succeeded is None:
        succeeded = sum(1 for item in report.get("activities", []) if item.get("rewarded"))
    print(f"requests   : {report['requests_sent']} HTTP attempt(s) (incl. 429); {succeeded}/{report['activity_total']} targeted rewarded requests succeeded")
    for index, item in enumerate(report["activities"], 1):
        pass_tag = f" pass={item.get('pass_index')}" if report.get("passes_requested", 1) > 1 else ""
        attempt_tag = f" attempt={item.get('attempt', 1)}"
        line = (
            f"[{index}]{pass_tag}{attempt_tag} activityId32={item['activity_id']} status={item['status']} "
            f"HashStatus={item['hash_status']} accepted={item['accepted']} rewarded={item['rewarded']}"
        )
        print(line)
        if item["rewards"]:
            rewards = ", ".join(f"mixId={r['mixId']} x{r['amount']}" for r in item["rewards"])
            print(f"    rewards: {rewards}")
        if item.get("network_error"):
            print(f"    network_error: {item['network_error']}")
        if item.get("error_fields"):
            print(f"    error_fields: {item['error_fields']}")
        if item.get("retry_after"):
            print(f"    retry_after: {item['retry_after']}")
    if report.get("rate_limited"):
        print(f"rate_limit : HTTP 429 observed {report.get('rate_limit_events', 0)} time(s); completed bounded wait(s) {report.get('rate_limit_waits', 0)}; retry limit {report.get('max_rate_limit_retries', 0)}")
    if report.get("send_mode") == "burst":
        print(f"send mode  : burst; batch_size={report.get('batch_size')}, batch_count={report.get('batch_count')}, batch_cooldown={report.get('batch_cooldown_seconds'):g}s")
    if report["stopped_reason"]:
        print(f"stopped    : {report['stopped_reason']}")
    print(f"result     : ok={report['ok']}")


def _resolve_cli_send_policy(args) -> dict:
    """Validate mode-only CLI inputs and derive the total passes for burst."""
    common = dict(rate_limit_cooldown=args.rate_limit_cooldown, max_rate_limit_retries=args.max_rate_limit_retries)
    if args.send_mode == "burst":
        if args.passes is not None:
            raise ClientError("--passes is steady-only; in burst use --batch-size and --batch-count (total rounds = batch_size * batch_count)")
        if args.pass_interval is not None:
            raise ClientError("--pass-interval is steady-only; burst uses --batch-cooldown")
        batch_size = DEFAULT_BATCH_SIZE if args.batch_size is None else args.batch_size
        batch_count = DEFAULT_BATCH_COUNT if args.batch_count is None else args.batch_count
        batch_cooldown = DEFAULT_BATCH_COOLDOWN_SECONDS if args.batch_cooldown is None else args.batch_cooldown
        validate_send_policy(
            send_mode="burst", batch_size=batch_size, batch_count=batch_count,
            batch_cooldown=batch_cooldown, **common,
        )
        return {"passes": batch_size * batch_count, "pass_interval": DEFAULT_PASS_INTERVAL_SECONDS,
                "batch_size": batch_size, "batch_count": batch_count,
                "batch_cooldown": float(batch_cooldown), **common}
    for flag, value in (("--batch-size", args.batch_size), ("--batch-count", args.batch_count), ("--batch-cooldown", args.batch_cooldown)):
        if value is not None:
            raise ClientError(f"{flag} is burst-only; select --send-mode burst or omit it in steady")
    passes = 1 if args.passes is None else args.passes
    interval = DEFAULT_PASS_INTERVAL_SECONDS if args.pass_interval is None else args.pass_interval
    validate_send_policy(send_mode="steady", **common)
    return {"passes": passes, "pass_interval": interval, "batch_size": None, "batch_count": None,
            "batch_cooldown": None, **common}


def _cmd_redeem(args) -> int:
    saved_probe = None
    try:
        token = token_store.load_token() if args.saved_token else read_session_token(args.token_file)
        keyblock = _resolve_keyblock(args)
        selected_activity = activity_for_reward_mix(args.mix_id)
        selected_activities = (selected_activity,)
        policy = _resolve_cli_send_policy(args)
        validate_run_inputs(
            token=token, ua=args.ua, key_id=args.key_id, keyblock=keyblock,
            activities=selected_activities, timeout=args.timeout, delay=args.delay,
            passes=policy["passes"], pass_interval=policy["pass_interval"],
        )
        if args.saved_token:
            saved_probe = probe_token(token=token, keyblock=keyblock, ua=args.ua, key_id=args.key_id, timeout=args.timeout)
            if saved_probe["state"] != "valid":
                message = "saved token is invalid or superseded by a new login; capture again" if saved_probe["state"] == "invalid" else "saved token liveness could not be confirmed (transient network/HTTP); not treating it as invalid or sending rewards"
                print(f"error: {message} (status={saved_probe.get('status')})", file=sys.stderr)
                return 1 if saved_probe["state"] == "invalid" else 2
            if not args.json:
                print(f"saved token liveness: valid (HTTP 200, sha8={token_sha8(token)})", flush=True)
    except (OSError, ClientError, KeyblockError, SigningError, token_store.TokenStoreError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not args.confirm_send:
        plan = {
            "mode": "dry-run",
            "host": HOST,
            "path": "/api/Operation/Mission/ActivityV2",
            "method": "POST",
            "token_masked": f"<session UUID, 36 chars, sha8={token_sha8(token)}>",
            "key_id": args.key_id,
            "ua": args.ua,
            "keyblock_bytes": len(keyblock),
            "reward_mix_id": args.mix_id,
            "activities": list(selected_activities),
            "passes_requested": policy["passes"],
            "pass_interval_seconds": float(policy["pass_interval"]) if args.send_mode == "steady" else None,
            "send_mode": args.send_mode, "batch_size": policy["batch_size"],
            "batch_count": policy["batch_count"],
            "batch_cooldown_seconds": policy["batch_cooldown"],
            "rate_limit_cooldown_seconds": float(args.rate_limit_cooldown), "max_rate_limit_retries": args.max_rate_limit_retries,
            "max_requests": len(selected_activities) * policy["passes"],
            "max_http_attempts_without_429": len(selected_activities) * policy["passes"] + args.max_rate_limit_retries,
            "saved_token_probe": saved_probe,
        }
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            _print_plan(plan)
        return 0

    if not args.json:
        mode_text = (f"burst mode: {policy['batch_size']} passes per batch x {policy['batch_count']} batches = {policy['passes']} total passes back-to-back, {policy['batch_cooldown']:g}s cooldown after each full batch before the next" if args.send_mode == "burst" else f"steady mode: {policy['pass_interval']:g}s cooldown between rewarded passes")
        retry_text = ("HTTP 429 stops immediately (max 0 waits/run)." if args.max_rate_limit_retries == 0 else f"HTTP 429 waits {args.rate_limit_cooldown:g}s and retries the pending pass (max {args.max_rate_limit_retries} waits/run).")
        intro = (f"Sending {policy['passes']} sequential pass(es) with the same session token: one signed ActivityV2 POST per pass for selected reward mixId {args.mix_id} (activity {selected_activity}); {mode_text}. " + retry_text + " Other failures stop.")
        print(intro, flush=True)
        if args.send_mode == "steady" and policy["passes"] > 1 and policy["pass_interval"] < DEFAULT_PASS_INTERVAL_SECONDS:
            print(f"warning: pass cooldown {policy['pass_interval']:g}s is below the measured-safe default {DEFAULT_PASS_INTERVAL_SECONDS:g}s; HTTP 429 is more likely.", flush=True)
        if args.send_mode == "burst" and policy["batch_cooldown"] < 60:
            print(f"warning: batch cooldown {policy['batch_cooldown']:g}s is below the observed full-recovery range (~58-60s); risk of 429/partial recovery.", flush=True)
        if args.send_mode == "burst" and policy["batch_size"] >= 9:
            print(f"warning: batch size {policy['batch_size']} reaches the observed 9-success failure boundary; default {DEFAULT_BATCH_SIZE} leaves margin.", flush=True)
    def _cli_progress(event: dict) -> None:
        if args.json: return
        if event.get("event") == "cooldown":
            if event.get("kind") == "rate_limit":
                print(f"[429] pass {event['pass_index']}: waiting {event['waited_seconds']:g}s before bounded retry", flush=True)
            else:
                print(f"[burst] completed {event['completed_passes']} pass(es): waiting {event['waited_seconds']:g}s before pass {event['next_pass_index']}", flush=True)
        elif event.get("event") == "resume" and event.get("kind") == "batch":
            print(f"[burst] resuming at pass {event['next_pass_index']}", flush=True)
    try:
        report = redeem_passes(
            token=token, keyblock=keyblock, ua=args.ua, key_id=args.key_id,
            timeout=args.timeout, delay=args.delay,
            passes=policy["passes"], pass_interval=policy["pass_interval"],
            reward_mix_id=args.mix_id, send_mode=args.send_mode, batch_size=policy["batch_size"] if args.send_mode == "burst" else DEFAULT_BATCH_SIZE,
            batch_cooldown=policy["batch_cooldown"] if policy["batch_cooldown"] is not None else DEFAULT_BATCH_COOLDOWN_SECONDS,
            rate_limit_cooldown=args.rate_limit_cooldown,
            max_rate_limit_retries=args.max_rate_limit_retries, progress=_cli_progress,
        )
    except ClientError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out_fp = None
    if args.out:
        try:
            out_fp = _write_report(report, args.out)
        except OSError as exc:
            print(f"warning: run completed but sanitized report could not be written: {exc}", file=sys.stderr)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_report(report)
        if out_fp:
            print(f"sanitized report: {out_fp}")
        if report["ok"]:
            print("Requested work finished and was rewarded.")
        else:
            print(f"Run ended without completing the plan: {report['stopped_reason']}.")
    return 0 if report["ok"] else 1


def _cmd_capture(args) -> int:
    out = Path(args.out).expanduser()
    if runtime.is_protected_path(out):
        print("error: --out for the captured token must be outside the repository/package tree", file=sys.stderr)
        return 2
    try:
        token = capture_token(
            timeout=args.timeout, launch_game=args.launch_game,
            listen_ip=args.listen_ip, crl_port=args.crl_port,
        )
        saved = write_token_file(out, token)
    except (CaptureError, ElevationError, OSError, CertificateError, KeyblockError) as exc:
        print(f"capture failed: {exc}", file=sys.stderr)
        return 1
    vault_saved = False
    if args.save_token:
        try:
            token_store.save_token(token); vault_saved = True
        except token_store.TokenStoreError as exc:
            print(f"capture succeeded but encrypted vault save failed: {exc}", file=sys.stderr)
            return 1
    print(f"[capture] session token saved (not displayed): {saved}  sha8={token_sha8(token)}, length=36")
    if vault_saved:
        print("[capture] token also saved in the per-user DPAPI-encrypted vault; reuse with `redeem --saved-token` (auto probe).")
    print(
        "[capture] Note: after hosts and CA trust were restored, the relay closed its listener and "
        f"drained existing game connections for up to {DEFAULT_DRAIN_SECONDS:g}s before stopping. "
        "If the game still shows a transient network error (e.g. Error 56), wait/retry; "
        "such errors can also be occasional upstream faults."
    )
    print("[capture] Next (optional, real reward requests):")
    print(f'  python -m hd2bluecoin redeem --token-file "{saved}" --confirm-send')
    print(f'  python -m hd2bluecoin redeem --token-file "{saved}" --passes 5 --confirm-send')
    return 0


def _cmd_token(args) -> int:
    try:
        if args.action == "save":
            if not args.token_file:
                print("error: token save requires --token-file", file=sys.stderr); return 2
            token_store.save_token(read_session_token(args.token_file))
            meta = token_store.vault_metadata()
            print("saved token encrypted with Windows DPAPI (current user)." + (f" sha8={meta.get('token_sha8')}" if meta.get('token_sha8') else ""))
            print("the plaintext --token-file source was not removed; delete it separately when no longer needed.")
            return 0
        if args.action == "delete":
            removed = token_store.delete_token()
            print("saved token removed." if removed else "no saved token was present.")
            return 0
        meta = token_store.vault_metadata()
        if args.action == "status":
            print(json.dumps(meta, ensure_ascii=False) if args.json else ("saved token: present" + (f" (sha8={meta.get('token_sha8')}, saved_utc={meta.get('saved_utc')})" if meta.get('readable') else " but unreadable/unrecognized")) if meta.get('exists') else "no saved token.")
            return 0
        token = token_store.load_token(); keyblock = _resolve_keyblock(args)
        result = probe_token(token=token, keyblock=keyblock, timeout=args.timeout)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"saved token probe: {result['state']} (HTTP {result['status']}, sha8={result['token_sha8']}, elapsed={result['elapsed_seconds']}s)")
            if result['state'] == 'invalid': print("The session is no longer valid (likely superseded by a new login). Capture again; do not send rewards with it.")
            elif result['state'] == 'unknown': print("Liveness is unknown (transient network or unexpected HTTP status); this is not proof the token is invalid.")
        return 0 if result['state'] == 'valid' else (1 if result['state'] == 'invalid' else 2)
    except (OSError, ClientError, KeyblockError, SigningError, token_store.TokenStoreError) as exc:
        print(f"error: {exc}", file=sys.stderr); return 2

def _cmd_cleanup(_args) -> int:
    try:
        cleanup_stale_capture()
        return 0
    except (CaptureError, ElevationError, OSError, CertificateError) as exc:
        print(f"cleanup failed: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    # A frozen exe re-enters itself with this private flag for the elevated
    # helper.  Handle it before argparse so no CLI/GUI arguments are parsed
    # and no window is shown by the windowed build.
    from ._privileged import maybe_run_helper

    helper_code = maybe_run_helper(argv)
    if helper_code is not None:
        return helper_code
    args = build_parser().parse_args(argv)
    if args.command == "capture":
        return _cmd_capture(args)
    if args.command == "cleanup":
        return _cmd_cleanup(args)
    if args.command == "token":
        return _cmd_token(args)
    if args.command == "redeem":
        return _cmd_redeem(args)
    raise AssertionError(f"unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
