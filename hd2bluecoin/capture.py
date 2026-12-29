"""Built-in, self-contained token capture orchestration.

Lifecycle:
  1. restore any stale capture state, verify hosts is clean;
  2. resolve the real API addresses BEFORE hosts is changed;
  3. generate an ephemeral local CA/leaf/CRL and start loopback CRL + TLS relay;
  4. ask the elevated helper (UAC) to trust our CA and map the API host locally;
  5. wait for a Stingray request whose Authorization carries a session UUID;
  6. restore hosts FIRST, verify it is clean, remove CA trust, then stop servers.

No token is printed or persisted here; the CLI writes it only to the caller's
chosen private file after cleanup succeeds.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import time
from datetime import datetime, timezone
from pathlib import Path

from .certs import CertificateError, generate_capture_certs, pick_crl_port, validate_loopback_ipv4
from .constants import API_HOST, HOSTS_MARKER
from .elevation import ElevationError, run_privileged_helper
from .hostsfile import active_api_mappings, decode_hosts, has_our_mapping, system_hosts_path
from .paths import capture_home
from .proxy import CRLServer, CaptureProxyError, CaptureProxyServer


class CaptureError(RuntimeError):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _cleanup_private_files(home: Path) -> None:
    home = home.resolve()
    for name in ("certs",):
        target = (home / name).resolve()
        if home in target.parents and target.exists():
            shutil.rmtree(target, ignore_errors=True)
    for name in ("state.json", "privilege-result.json", "hosts.original.bak", "state.json.tmp"):
        try:
            (home / name).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _hosts_text() -> str:
    try:
        return decode_hosts(system_hosts_path().read_bytes())
    except OSError as exc:
        raise CaptureError(f"cannot read hosts file: {exc}") from exc


def resolve_origin_ips(host: str = API_HOST) -> list[str]:
    """Resolve real API IPv4 addresses; call only while hosts is clean."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise CaptureError(f"cannot resolve real API host {host}: {exc}") from exc
    out: list[str] = []
    for family, _type, _proto, _canon, sockaddr in infos:
        if family == socket.AF_INET:
            ip = sockaddr[0]
            if ip not in out:
                out.append(ip)
    if not out:
        raise CaptureError(f"no IPv4 address resolved for {host}")
    return out


def local_ip_for_route(origin_ip: str) -> str:
    """Pick the local non-loopback IPv4 used to reach the real origin."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((origin_ip, 443))
        candidate = sock.getsockname()[0]
    except OSError as exc:
        raise CaptureError(f"cannot determine local route to {origin_ip}: {exc}") from exc
    finally:
        sock.close()
    try:
        return validate_loopback_ipv4(candidate)
    except CertificateError as exc:
        raise CaptureError(
            f"local route address {candidate!r} is not a usable non-loopback IPv4; pass --listen-ip"
        ) from exc


def _result_path(home: Path) -> Path:
    return home / "privilege-result.json"


def _disarm_with_helper(home: Path, log) -> tuple[dict | None, bool]:
    state_file = home / "state.json"
    result_file = _result_path(home)
    if not state_file.exists():
        return None, True
    try:
        result = run_privileged_helper("disarm", state_file=state_file, result_file=result_file)
    except ElevationError as exc:
        log(f"[capture] cleanup elevation failed: {exc}")
        return None, False
    log(
        "[capture] cleanup helper: hosts_clean=%s cert_removed=%s"
        % (result.get("hosts_clean"), result.get("cert_removed"))
    )
    return result, bool(result.get("hosts_clean"))


def cleanup_stale_capture(*, log=print) -> dict:
    """Restore a previous crashed/armed capture; idempotent when already clean."""
    if os.name != "nt":
        raise CaptureError("built-in capture is supported on Windows only")
    home = capture_home()
    state_file = home / "state.json"
    result_file = _result_path(home)
    if not state_file.exists():
        active = active_api_mappings(_hosts_text(), API_HOST)
        if active:
            raise CaptureError(
                "hosts maps the API host but no capture state exists; restore hosts manually or with the other tool first"
            )
        _cleanup_private_files(home)
        log("[capture] no active capture state; nothing to restore.")
        return {"cleaned": False, "hosts_clean": True}
    result, hosts_clean = _disarm_with_helper(home, log)
    if not hosts_clean:
        detail = "" if result is None else f": {result.get('error', 'hosts still mapped')}"
        raise CaptureError(
            "could not restore hosts/certificate automatically"
            + detail
            + f"; state kept at {state_file}. Retry `python -m hd2bluecoin cleanup`."
        )
    if not result or not result.get("ok"):
        detail = "" if not result else str(result.get("error", "certificate removal failed"))
        raise CaptureError(
            "hosts is clean, but local CA removal did not verify: "
            + detail
            + ". State kept; retry `python -m hd2bluecoin cleanup`."
        )
    # Hosts is verified clean and the CA is removed; safe to stop/drop private files.
    _cleanup_private_files(home)
    log("[capture] stale capture cleaned: hosts restored, local CA trust removed.")
    return {"cleaned": True, "hosts_clean": True, "helper": result}


def capture_token(
    *,
    timeout: float = 180.0,
    launch_game: bool = False,
    listen_ip: str | None = None,
    crl_port: int | None = None,
    log=print,
) -> str:
    """Arm local capture, wait for the test account's live session token, fully restore."""
    if os.name != "nt":
        raise CaptureError("built-in capture is supported on Windows only")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not (5 <= float(timeout) <= 1800):
        raise CaptureError("capture timeout must be between 5 and 1800 seconds")
    home = capture_home()
    home.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home, 0o700)
    except OSError:
        pass

    # Recover from an earlier crash before inspecting/resolving anything.
    if (home / "state.json").exists():
        log("[capture] found previous capture state; restoring first ...")
        cleanup_stale_capture(log=log)
    else:
        active = active_api_mappings(_hosts_text(), API_HOST)
        if active:
            raise CaptureError(
                "hosts already contains an active mapping for the API host: "
                + active[0].strip()
                + ". Restore it before using built-in capture."
            )
        _cleanup_private_files(home)

    # Resolve the real origin BEFORE modifying hosts. This is essential.
    origin_ips = resolve_origin_ips(API_HOST)
    if listen_ip:
        try:
            ip = validate_loopback_ipv4(listen_ip)
        except CertificateError as exc:
            raise CaptureError(str(exc)) from exc
    else:
        ip = local_ip_for_route(origin_ips[0])

    try:
        crl_p = pick_crl_port(crl_port)
        cert_dir = home / "certs"
        meta = generate_capture_certs(cert_dir, host=API_HOST, crl_port=crl_p)
    except (CertificateError, OSError) as exc:
        _cleanup_private_files(home)
        raise CaptureError(f"could not prepare capture certificates: {exc}") from exc

    state_file = home / "state.json"
    result_file = _result_path(home)
    state = {
        "version": 1,
        "phase": "prepared",
        "api_host": API_HOST,
        "marker": HOSTS_MARKER,
        "listen_ip": ip,
        "hosts_line": f"{ip} {API_HOST} {HOSTS_MARKER}",
        "cert_dir": str(cert_dir),
        "anchor_cer": meta["anchor_cer"],
        "anchor_pem": meta["anchor_pem"],
        "ca_thumbprint": meta["ca_thumbprint_sha1"],
        "ca_sha256": meta["ca_sha256"],
        "crl_port": crl_p,
        "origin_ips": origin_ips,
        "pid": os.getpid(),
        "prepared_at": _now_iso(),
    }
    _write_state(state_file, state)

    crl_server: CRLServer | None = None
    proxy: CaptureProxyServer | None = None
    armed = False
    failed_cleanup = False
    try:
        crl_server = CRLServer(meta["crl_der"], crl_p)
        crl_server.start()
        proxy = CaptureProxyServer(
            listen_ip=ip,
            certfile=meta["server_pem"],
            keyfile=meta["server_key"],
            origin_ips=origin_ips,
            on_log=lambda message: log("[capture] " + message),
        )
        proxy.start()
    except Exception as exc:
        if proxy is not None:
            proxy.stop()
        if crl_server is not None:
            crl_server.stop()
        _cleanup_private_files(home)
        raise CaptureError(
            f"could not start local capture services on {ip}: {exc}. "
            "Ensure port 443 is free and the listen IP is local; no hosts change was made."
        ) from exc

    token: str | None = None
    log(f"[capture] local CRL: http://127.0.0.1:{crl_p}/ca.crl")
    log(f"[capture] local TLS relay listening: {ip}:443 -> {', '.join(origin_ips)}:443 (verified TLS)")
    log("[capture] requesting one UAC elevation for temporary hosts mapping + local CA trust ...")
    try:
        try:
            arm_result = run_privileged_helper("arm", state_file=state_file, result_file=result_file)
        except ElevationError as exc:
            raise CaptureError(f"arming was not authorized: {exc}") from exc
        if not arm_result.get("ok"):
            raise CaptureError("arming helper failed: " + str(arm_result.get("error", "unknown error")))
        armed = True
        state["phase"] = "armed"
        state["armed_at"] = _now_iso()
        _write_state(state_file, state)
        log(f"[capture] armed. hosts now maps {API_HOST} -> {ip}; CA trust installed for this session.")
        if launch_game:
            try:
                os.startfile("steam://rungameid/553850")  # type: ignore[attr-defined]
                log("[capture] requested Steam launch of Helldivers 2.")
            except Exception as exc:
                log(f"[capture] could not request Steam launch ({type(exc).__name__}); start the game manually.")
        log(
            f"[capture] waiting up to {int(timeout)}s for a Stingray request containing "
            "`Authorization: session <UUID>`. Start/login with your own test account; make normal in-game requests."
        )
        deadline = time.monotonic() + float(timeout)
        try:
            while time.monotonic() < deadline:
                remaining = max(0.0, min(0.25, deadline - time.monotonic()))
                token = proxy.wait_for_token(remaining)
                if token:
                    break
        except KeyboardInterrupt:
            log("[capture] interrupted; restoring network before exiting.")
            token = proxy.token
    finally:
        # IMPORTANT: never set the stop flag before hosts has been restored and
        # verified clean. A failed restore must leave the relay alive.
        disarm_result, hosts_clean = _disarm_with_helper(home, log)
        if not hosts_clean:
            failed_cleanup = True
            log(
                "[capture] CRITICAL: hosts restore did not verify. The local relay is intentionally "
                "left running in this process to avoid a network black hole. Fix hosts (retry cleanup) "
                "before terminating this process."
            )
        else:
            if proxy is not None:
                proxy.stop()
            if crl_server is not None:
                crl_server.stop()
            cert_removed = bool(disarm_result and disarm_result.get("cert_removed"))
            if cert_removed:
                _cleanup_private_files(home)
                log("[capture] cleanup complete: hosts verified clean, local CA removed, relay stopped.")
            else:
                detail = "" if not disarm_result else str(disarm_result.get("error", ""))
                log(
                    "[capture] WARNING: hosts restored and relay stopped, but local CA removal did not verify"
                    + (f" ({detail})" if detail else "")
                    + ". State retained; run `python -m hd2bluecoin cleanup`."
                )

    if failed_cleanup:
        raise CaptureError("hosts cleanup failed; relay left running. Retry `python -m hd2bluecoin cleanup`.")
    if not disarm_result or not disarm_result.get("ok"):
        raise CaptureError(
            "captured session was not returned because local CA cleanup was incomplete; "
            "run `python -m hd2bluecoin cleanup` and retry capture."
        )
    if token is None:
        raise CaptureError(
            "capture timed out or was interrupted before a Stingray session token was observed; "
            "hosts and local trust were cleaned up."
        )
    return token


def write_token_file(path: str | Path, token: str) -> Path:
    fp = Path(path)
    if not (fp.parent.exists() or str(fp.parent) == ""):
        fp.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(fp.parent, 0o700)
    except OSError:
        pass
    fp.write_text(token + "\n", encoding="ascii")
    try:
        os.chmod(fp, 0o600)
    except OSError:
        pass
    return fp


def token_sha8(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]
