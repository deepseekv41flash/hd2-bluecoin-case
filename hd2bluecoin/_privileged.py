"""Elevated-only helper for temporary Root trust/hosts mapping and a narrow firewall rule.

Run only through hd2bluecoin.elevation after a UAC prompt. All inputs are
validated against the product's private capture directory and fixed API host.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from .constants import API_HOST, HOSTS_MARKER
from .hostsfile import (
    active_api_mappings,
    add_mapping,
    decode_hosts,
    encode_hosts,
    has_our_mapping,
    remove_marker_lines,
    system_hosts_path,
)
from .paths import capture_home
from .runtime import HELPER_FLAG, is_frozen

_THUMB_RE = re.compile(r"^[0-9A-F]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FIREWALL_RULE_PREFIX = "HD2 BlueCoin Case Capture Relay"
FIREWALL_GROUP = "HD2 BlueCoin Case"

# Runs as the already-elevated helper before the relay starts listening.  The
# rule is deliberately narrow: inbound TCP 443 only, for this one executable.
# Windows would otherwise show the Defender Firewall 'allow this app' prompt
# (and remember a much broader all-port TCP+UDP rule if the user clicks Allow).
_FIREWALL_ADD_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$name = $env:HD2BC_FW_RULE_NAME
$program = $env:HD2BC_FW_PROGRAM
$existing = @(Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue)
foreach ($r in $existing) { $r | Remove-NetFirewallRule -ErrorAction Stop }
New-NetFirewallRule -DisplayName $name -Group 'HD2 BlueCoin Case' `
  -Description 'Allow the local capture relay (TCP 443) for this executable only.' `
  -Direction Inbound -Action Allow -Protocol TCP -LocalPort 443 `
  -Program $program -Profile Any -Enabled True | Out-Null
$rule = @(Get-NetFirewallRule -DisplayName $name -ErrorAction Stop)
if ($rule.Count -ne 1) { throw 'firewall rule verification failed: expected one rule' }
$app = $rule[0] | Get-NetFirewallApplicationFilter -ErrorAction Stop
if ($app.Program -ne $program) { throw 'firewall rule verification failed: program mismatch' }
$port = $rule[0] | Get-NetFirewallPortFilter -ErrorAction Stop
if ([string]$port.LocalPort -ne '443') { throw 'firewall rule verification failed: port mismatch' }
"""
_FIREWALL_DELETE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$name = $env:HD2BC_FW_RULE_NAME
$existing = @(Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue)
foreach ($r in $existing) { $r | Remove-NetFirewallRule -ErrorAction Stop }
"""


class PrivilegedError(RuntimeError):
    pass


def _write_result(path: Path, payload: dict) -> None:
    home = capture_home().resolve()
    try:
        target = path.resolve()
    except OSError:
        target = path.absolute()
    if home not in target.parents:
        raise PrivilegedError("result file must be inside the private capture directory")
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _certutil_exe() -> Path:
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    return Path(root) / "System32" / "certutil.exe"


def _certutil(args: list[str], *, timeout: float = 30.0) -> tuple[int, str]:
    flags = 0x08000000 if os.name == "nt" else 0
    try:
        proc = subprocess.run(
            [str(_certutil_exe()), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=timeout, creationflags=flags, check=False,
        )
    except OSError as exc:
        raise PrivilegedError(f"certutil could not run: {exc}") from exc
    output = proc.stdout.decode("mbcs" if os.name == "nt" else "utf-8", "replace")
    return int(proc.returncode), output


def _install_root_ca(anchor_cer: Path) -> None:
    code, out = _certutil(["-addstore", "-f", "Root", str(anchor_cer)])
    if code != 0:
        raise PrivilegedError(f"certutil -addstore Root failed ({code}): {out.strip()[:500]}")


def _cert_present(thumbprint: str) -> bool:
    code, _out = _certutil(["-store", "Root", thumbprint])
    return code == 0


def _remove_root_ca(thumbprint: str) -> bool:
    if not _cert_present(thumbprint):
        return True
    code, out = _certutil(["-delstore", "Root", thumbprint])
    if code != 0:
        raise PrivilegedError(f"certutil -delstore Root failed ({code}): {out.strip()[:500]}")
    if _cert_present(thumbprint):
        raise PrivilegedError("certificate still present after certutil -delstore Root")
    return True


def _powershell_exe() -> Path:
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    return Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def _run_powershell(script: str, *, extra_env: dict[str, str], timeout: float = 40.0) -> tuple[int, str]:
    flags = 0x08000000 if os.name == "nt" else 0
    env = os.environ.copy()
    env.update(extra_env)
    try:
        proc = subprocess.run(
            [
                str(_powershell_exe()), "-NoLogo", "-NoProfile", "-NonInteractive",
                "-ExecutionPolicy", "Bypass", "-Command", script,
            ],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
            creationflags=flags, env=env, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PrivilegedError(f"Windows Firewall helper could not run PowerShell: {exc}") from exc
    output = proc.stdout.decode("mbcs" if os.name == "nt" else "utf-8", "replace")
    return int(proc.returncode), output


def _firewall_rule_name(program: str) -> str:
    normalized = os.path.normcase(os.path.abspath(program))
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:10]
    return f"{FIREWALL_RULE_PREFIX} {digest}"


def _ensure_firewall_rule() -> dict | None:
    """Pre-authorise only this frozen executable for inbound TCP 443.

    Source runs are skipped on purpose: allowing python.exe would be much
    broader than allowing the product executable.  Frozen CLI and GUI each get
    their own path-hashed rule, so alternating them does not undo each other.
    """
    if not is_frozen():
        return None
    program = str(Path(sys.executable).resolve())
    if not program.lower().endswith(".exe") or not Path(program).is_file():
        raise PrivilegedError("firewall rule target is not an existing executable")
    name = _firewall_rule_name(program)
    code, out = _run_powershell(
        _FIREWALL_ADD_SCRIPT,
        extra_env={"HD2BC_FW_RULE_NAME": name, "HD2BC_FW_PROGRAM": program},
    )
    if code != 0:
        try:
            _remove_firewall_rule(name)
        except Exception:
            pass
        raise PrivilegedError(f"could not prepare Windows Firewall allow rule ({code}): {out.strip()[:400]}")
    return {"rule_name": name, "program": program}


def _remove_firewall_rule(rule_name: str) -> None:
    if not isinstance(rule_name, str) or not rule_name.startswith(FIREWALL_RULE_PREFIX + " "):
        raise PrivilegedError("refusing to remove an unexpected firewall rule name")
    code, out = _run_powershell(_FIREWALL_DELETE_SCRIPT, extra_env={"HD2BC_FW_RULE_NAME": rule_name})
    if code != 0:
        raise PrivilegedError(f"could not remove firewall allow rule ({code}): {out.strip()[:400]}")


def _validate_state(state_file: Path) -> dict:
    home = capture_home().resolve()
    candidate = state_file.resolve()
    if home not in candidate.parents:
        raise PrivilegedError("state file is outside the approved capture directory")
    try:
        state = json.loads(candidate.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PrivilegedError(f"cannot read capture state: {exc}") from exc
    if not isinstance(state, dict) or state.get("version") != 1:
        raise PrivilegedError("unsupported capture state")
    if state.get("api_host") != API_HOST or state.get("marker") != HOSTS_MARKER:
        raise PrivilegedError("capture state targets an unexpected host or marker")
    try:
        addr = ipaddress.IPv4Address(str(state.get("listen_ip")))
    except ValueError as exc:
        raise PrivilegedError("invalid capture listen IP") from exc
    if addr.is_loopback or addr.is_unspecified:
        raise PrivilegedError("capture listen IP must be non-loopback")
    expected_line = f"{addr} {API_HOST} {HOSTS_MARKER}"
    if state.get("hosts_line") != expected_line:
        raise PrivilegedError("managed hosts line does not match validated fields")
    thumbprint = str(state.get("ca_thumbprint", ""))
    if not _THUMB_RE.fullmatch(thumbprint):
        raise PrivilegedError("invalid CA thumbprint in state")
    sha256 = str(state.get("ca_sha256", ""))
    if not _SHA256_RE.fullmatch(sha256):
        raise PrivilegedError("invalid CA digest in state")
    cert_dir = Path(str(state.get("cert_dir", ""))).resolve()
    anchor_cer = Path(str(state.get("anchor_cer", ""))).resolve()
    anchor_pem = Path(str(state.get("anchor_pem", ""))).resolve()
    if home not in cert_dir.parents or anchor_cer.parent != cert_dir or anchor_pem.parent != cert_dir:
        raise PrivilegedError("certificate paths are outside the approved capture directory")
    if anchor_cer.name != "anchor.cer" or anchor_pem.name != "anchor.pem":
        raise PrivilegedError("unexpected certificate filenames")
    state = dict(state)
    state["_anchor_cer"] = anchor_cer
    state["_anchor_pem"] = anchor_pem
    state["_cert_dir"] = cert_dir
    state["_ca_sha256"] = sha256
    state["_thumbprint"] = thumbprint
    return state


def _read_hosts(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def _write_hosts(path: Path, data: bytes) -> None:
    last_error: OSError | None = None
    for _ in range(4):
        try:
            with open(path, "r+b") as fh:
                fh.seek(0)
                fh.write(data)
                fh.truncate()
                fh.flush()
                os.fsync(fh.fileno())
            return
        except FileNotFoundError:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            return
        except OSError as exc:
            last_error = exc
            time.sleep(0.25)
    raise PrivilegedError(f"cannot write hosts file: {last_error}")


def _backup_hosts(original: bytes) -> Path:
    home = capture_home()
    home.mkdir(parents=True, exist_ok=True)
    backup = home / "hosts.original.bak"
    backup.write_bytes(original)
    return backup


def _arm(state: dict) -> dict:
    anchor = state["_anchor_cer"]
    if not anchor.is_file():
        raise PrivilegedError("CA certificate file is missing")
    if hashlib.sha256(anchor.read_bytes()).hexdigest() != state["_ca_sha256"]:
        raise PrivilegedError("CA certificate digest does not match capture state")
    hosts = system_hosts_path()
    original = _read_hosts(hosts)
    text = decode_hosts(original)
    if active_api_mappings(text, API_HOST):
        raise PrivilegedError(
            "hosts already contains an active mapping for the API host; restore it before capture"
        )
    backup = _backup_hosts(original)
    new_text = add_mapping(text, state["hosts_line"], API_HOST)
    new_bytes = encode_hosts(new_text)
    cert_installed = False
    hosts_touched = False
    firewall: dict | None = None
    try:
        # Must exist before the parent binds the relay: Windows prompts at the
        # first non-loopback listen if no allowing rule matches this exact exe.
        firewall = _ensure_firewall_rule()
        _install_root_ca(anchor)
        cert_installed = True
        hosts_touched = True
        _write_hosts(hosts, new_bytes)
        after = decode_hosts(_read_hosts(hosts))
        if not has_our_mapping(after, API_HOST) or len(active_api_mappings(after, API_HOST)) != 1:
            raise PrivilegedError("hosts verification after arm failed")
        result = {
            "ok": True, "action": "arm", "hosts_line": state["hosts_line"],
            "backup": str(backup), "cert_installed": True,
            "firewall_rule_added": bool(firewall),
        }
        if firewall:
            result["firewall_rule_name"] = firewall["rule_name"]
        return result
    except Exception as exc:
        # Best-effort rollback in reverse order. Never leave a partial arm.
        if hosts_touched:
            try:
                _write_hosts(hosts, original)
            except Exception:
                pass
        if cert_installed:
            try:
                _remove_root_ca(state["_thumbprint"])
            except Exception:
                pass
        if firewall:
            try:
                _remove_firewall_rule(firewall["rule_name"])
            except Exception:
                pass
        if isinstance(exc, PrivilegedError):
            raise
        raise PrivilegedError(str(exc)) from exc


def _disarm(state: dict) -> dict:
    hosts = system_hosts_path()
    original = _read_hosts(hosts)
    text = decode_hosts(original)
    new_text, removed = remove_marker_lines(text, HOSTS_MARKER)
    changed = new_text != text
    if changed:
        _write_hosts(hosts, encode_hosts(new_text))
    after = decode_hosts(_read_hosts(hosts))
    marker_remaining = HOSTS_MARKER in after
    active = active_api_mappings(after, API_HOST)
    hosts_clean = not marker_remaining and not active
    result = {
        "action": "disarm", "hosts_clean": hosts_clean, "marker_removed": removed,
        "hosts_modified": changed, "active_mappings_remaining": len(active),
    }
    if not hosts_clean:
        result.update(ok=False, cert_removed=False,
                      error="hosts still has an active API mapping; certificate left in place")
        return result
    cert_removed = False
    cert_error = None
    try:
        cert_removed = _remove_root_ca(state["_thumbprint"])
    except Exception as exc:
        cert_error = str(exc)
    backup = capture_home() / "hosts.original.bak"
    try:
        backup.unlink()
    except OSError:
        pass
    result.update(ok=bool(cert_removed), cert_removed=cert_removed)
    if cert_error:
        result["error"] = cert_error
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hd2bluecoin._privileged")
    ap.add_argument("action", choices=["arm", "disarm"])
    ap.add_argument("--state-file", required=True)
    ap.add_argument("--result-file", required=True)
    args = ap.parse_args(argv)
    state_file = Path(args.state_file)
    result_file = Path(args.result_file)
    try:
        state = _validate_state(state_file)
        result = _arm(state) if args.action == "arm" else _disarm(state)
    except Exception as exc:
        result = {"ok": False, "action": args.action, "error": str(exc)}
    try:
        _write_result(result_file, result)
    except Exception:
        return 3
    return 0 if result.get("ok") else 1


def maybe_run_helper(argv: list[str] | None = None) -> int | None:
    """Run the helper only when the private first argument matches.

    Used by both entry points before parsing CLI/GUI arguments.  Returns None
    for an ordinary invocation, otherwise the helper's process exit code.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != HELPER_FLAG:
        return None
    return main(args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
