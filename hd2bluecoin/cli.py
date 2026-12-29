"""Command-line entry point for the GPLv3 ActivityV2 application case."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .capture import CaptureError, capture_token, cleanup_stale_capture, write_token_file
from .certs import CertificateError
from .client import (
    DEFAULT_DELAY_SECONDS,
    HOST,
    KNOWN_ACTIVITIES,
    LEGACY_KEY_ID,
    LEGACY_UA,
    ClientError,
    read_session_token,
    redeem,
    token_sha8,
    validate_run_inputs,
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


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="hd2-bluecoin",
        description="GPLv3 ActivityV2 reward client — an application case for hd2-signature-lab",
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser(
        "redeem",
        help="send one pass over the three known reward activities (dry-run unless --confirm-send)",
        description=(
            "One sequential pass: at most one signed POST per known activity ID. "
            "No retry, no infinite loop, no Mission/end. Dry-run is the default."
        ),
    )
    p.add_argument("--token-file", required=True, help="private file containing only the current session UUID")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--exe", help="your helldivers2.exe (auto-detected via Steam if omitted)")
    source.add_argument("--keyblock-file", help="explicit 512-byte block, e.g. a research-lab candidate")
    p.add_argument("--ua", default=LEGACY_UA, help="User-Agent to sign with (default: verified legacy UA)")
    p.add_argument("--key-id", default=LEGACY_KEY_ID, help="Key_ID to sign with (default: legacy t8w6)")
    p.add_argument("--out", help="optional path for the sanitized JSON run report; keep it outside the repo")
    p.add_argument("--timeout", type=float, default=20.0, help="per-request timeout seconds (default 20)")
    p.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS, help="pause between rewarded requests (default 0.75s)")
    p.add_argument("--confirm-send", action="store_true", help="actually send up to three POST requests")
    p.add_argument("--json", action="store_true", help="print machine-readable sanitized JSON")

    cap = sub.add_parser(
        "capture",
        help="built-in local TLS capture: obtain the current session token from your own game traffic",
        description=(
            "Starts an ephemeral local CA/CRL and TLS relay, asks UAC to map the API host locally "
            "for this run, waits for a Stingray Authorization session UUID, then restores hosts "
            "and removes the CA before returning. No research repository or external toolkit is required."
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
    sub.add_parser("cleanup", help="restore hosts/local CA from an interrupted capture")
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
    print("mode       : DRY-RUN (no network connection)")
    print(f"request    : {plan['method']} https://{plan['host']}{plan['path']}")
    print(f"token      : {plan['token_masked']}")
    print(f"key_id     : {plan['key_id']}")
    print(f"UA         : {plan['ua']}")
    print(f"keyblock   : {plan['keyblock_bytes']} bytes loaded (value not displayed)")
    print(f"activities : {len(plan['activities'])} -> " + ", ".join(str(x) for x in plan["activities"]))
    for index, activity_id in enumerate(plan["activities"], 1):
        print(f"  [{index}] POST {plan['path']}  activityId32={activity_id}")
    print(f"One pass will send at most {len(plan['activities'])} requests, sequentially, stopping on first failure or empty rewards.")
    print("DRY-RUN: nothing was sent. Add --confirm-send to perform this one pass.")


def _print_report(report: dict) -> None:
    print(f"host/path  : {report['method']} https://{report['host']}{report['path']}")
    print(f"token      : {report['token_masked']}")
    print(f"requests   : {report['requests_sent']}/{report['activity_total']} sent")
    for index, item in enumerate(report["activities"], 1):
        line = (
            f"[{index}] activityId32={item['activity_id']} status={item['status']} "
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
    if report["stopped_reason"]:
        print(f"stopped    : {report['stopped_reason']} (no retry or further requests)")
    print(f"result     : ok={report['ok']}")


def _cmd_redeem(args) -> int:
    try:
        token = read_session_token(args.token_file)
        keyblock = _resolve_keyblock(args)
        validate_run_inputs(
            token=token, ua=args.ua, key_id=args.key_id, keyblock=keyblock,
            activities=KNOWN_ACTIVITIES, timeout=args.timeout, delay=args.delay,
        )
    except (OSError, ClientError, KeyblockError, SigningError) as exc:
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
            "activities": list(KNOWN_ACTIVITIES),
            "max_requests": len(KNOWN_ACTIVITIES),
        }
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            _print_plan(plan)
        return 0

    if not args.json:
        print(
            "Sending one sequential pass now: at most three signed ActivityV2 POSTs, no retry; "
            "stops at first non-rewarded result.",
            flush=True,
        )
    report = redeem(
        token=token, keyblock=keyblock, ua=args.ua, key_id=args.key_id,
        timeout=args.timeout, delay=args.delay,
    )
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
        print("One pass finished; this program will not retry or continue.")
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
    print(
        f"[capture] session token saved (not displayed): {saved}  "
        f"sha8={token_sha8(token)}, length=36"
    )
    print(
        "[capture] Note: the relay closed connections the running game was holding. "
        "hosts and CA trust are already restored; if the game shows a transient network error "
        "(e.g. Error 56), click Retry/wait a moment; such errors can also be occasional upstream faults."
    )
    print("[capture] Next (optional, real reward requests):")
    print(f'  python -m hd2bluecoin redeem --token-file "{saved}" --confirm-send')
    return 0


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
    if args.command == "redeem":
        return _cmd_redeem(args)
    raise AssertionError(f"unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
