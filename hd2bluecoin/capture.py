"""Built-in, self-contained token capture orchestration.

Lifecycle:
  1. restore any stale capture state, verify hosts is clean;
  2. resolve the real API addresses BEFORE hosts is changed;
  3. generate an ephemeral local CA/leaf/CRL;
  4. ask the elevated helper (UAC) BEFORE binding any non-loopback socket:
     a frozen exe first adds a narrow persistent firewall allow rule (this
     executable only, inbound TCP 443), then trusts our CA and maps the API host;
  5. start the loopback CRL server and non-loopback TLS relay;
  6. wait for a Stingray request whose Authorization carries a session UUID;
  7. restore hosts FIRST, verify it is clean, remove CA trust, then stop servers.
     The narrow firewall rule is intentionally kept (like a one-time Allow);
     local CA trust and hosts mapping are always temporary.

No token is printed or persisted here; the CLI writes it only to the caller's
chosen private file after cleanup succeeds.  The GUI keeps it in memory only.

Progress/event callbacks and cooperative cancellation are optional additions:
neither can skip the cleanup path, and no event ever contains the token.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .certs import CertificateError, generate_capture_certs, pick_crl_port, validate_loopback_ipv4
from .constants import API_HOST, HOSTS_MARKER
from .elevation import ElevationError, ElevationNotStarted, run_privileged_helper
from .hostsfile import active_api_mappings, decode_hosts, system_hosts_path
from .paths import capture_home
from .proxy import CRLServer, CaptureProxyError, CaptureProxyServer

# After hosts and CA trust are restored, existing game connections remain on
# the local relay until the peer closes them or this bounded window ends.
# 180s covers the game's launch/login bootstrap.  Live on 2026-12-30: 10s
# failed in a frozen build; 60s succeeded once in source but still hit Error 7
# in the final frozen capture (the intro was still playing when the tunnel
# closed).  The long window lets login finish on the existing tunnels.
DEFAULT_DRAIN_SECONDS = 180.0


class CaptureError(RuntimeError):
    """Structured capture failure with cleanup evidence.

    ``code`` is a stable machine-readable identifier; ``phase`` names the
    stage where the error was detected (or ``cleanup``).  ``hosts_clean``,
    ``cert_removed`` and ``cleanup_complete`` are booleans only when they were
    actually verified; ``None`` means unknown / not applicable.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "capture_failed",
        phase: str | None = None,
        hosts_clean: bool | None = None,
        cert_removed: bool | None = None,
        cleanup_complete: bool | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.phase = phase
        self.hosts_clean = hosts_clean
        self.cert_removed = cert_removed
        self.cleanup_complete = cleanup_complete
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        """Sanitized, JSON-safe description (never contains captured data)."""
        return {
            "code": self.code,
            "phase": self.phase,
            "message": str(self),
            "hosts_clean": self.hosts_clean,
            "cert_removed": self.cert_removed,
            "cleanup_complete": self.cleanup_complete,
        }


@dataclass(frozen=True)
class CaptureEvent:
    """One progress event delivered on the capture worker thread.

    Phases: preparing, stale_cleanup, resolving, certificates, starting,
    arming, armed, waiting, captured, cleanup, complete, error.
    Messages and data never include the session token.
    """

    phase: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CaptureResult:
    """Successful capture plus verification that cleanup completed."""

    token: str = field(repr=False)
    hosts_clean: bool
    cert_removed: bool
    elapsed_seconds: float
    phase: str = "complete"
    drain_complete: bool | None = None
    drain_seconds: float | None = None
    drain_force_closed: int | None = None
    drain_graceful_closed: int | None = None


ProgressCallback = Callable[[CaptureEvent], None]

# Services intentionally kept alive after a failed hosts restore.  They belong
# to this process; once cleanup later verifies hosts is clean, they can be
# stopped without leaving a black hole.  (A separate CLI cleanup process
# cannot stop these; GUI calls cleanup_stale_capture in the same process.)
_RETAINED_LOCK = threading.Lock()
_RETAINED_SERVICES: list[tuple[CaptureProxyServer | None, CRLServer | None]] = []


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


def _retain_services(proxy: CaptureProxyServer | None, crl_server: CRLServer | None) -> None:
    if proxy is None and crl_server is None:
        return
    with _RETAINED_LOCK:
        _RETAINED_SERVICES.append((proxy, crl_server))


def _stop_retained_services(log) -> int:
    """Stop services kept after a failed cleanup, once hosts is verified clean."""
    with _RETAINED_LOCK:
        services = list(_RETAINED_SERVICES)
        _RETAINED_SERVICES.clear()
    for proxy, crl_server in services:
        for label, server in (("relay", proxy), ("CRL", crl_server)):
            if server is None:
                continue
            try:
                if label == "relay":
                    report = server.stop(grace=DEFAULT_DRAIN_SECONDS)
                    if isinstance(report, dict):
                        log(
                            "[capture] retained relay drain: drained=%s waited=%.3fs graceful_closed=%s forced=%s"
                            % (
                                report.get("drained"),
                                float(report.get("waited_seconds", 0.0)),
                                report.get("graceful_closed"),
                                report.get("connections_force_closed"),
                            )
                        )
                else:
                    server.stop()
            except Exception as exc:  # keep trying the other service
                log(f"[capture] could not stop retained {label} service: {type(exc).__name__}")
    if services:
        log("[capture] stopped local capture services retained from an earlier failed cleanup.")
    return len(services)


def _hosts_text() -> str:
    try:
        return decode_hosts(system_hosts_path().read_bytes())
    except OSError as exc:
        raise CaptureError(
            f"cannot read hosts file: {exc}", code="hosts_read_failed", phase="prepare"
        ) from exc


def resolve_origin_ips(host: str = API_HOST) -> list[str]:
    """Resolve real API IPv4 addresses; call only while hosts is clean."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise CaptureError(
            f"cannot resolve real API host {host}: {exc}", code="origin_resolve_failed", phase="resolving"
        ) from exc
    out: list[str] = []
    for family, _type, _proto, _canon, sockaddr in infos:
        if family == socket.AF_INET:
            ip = sockaddr[0]
            if ip not in out:
                out.append(ip)
    if not out:
        raise CaptureError(
            f"no IPv4 address resolved for {host}", code="origin_resolve_failed", phase="resolving"
        )
    return out


def local_ip_for_route(origin_ip: str) -> str:
    """Pick the local non-loopback IPv4 used to reach the real origin."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((origin_ip, 443))
        candidate = sock.getsockname()[0]
    except OSError as exc:
        raise CaptureError(
            f"cannot determine local route to {origin_ip}: {exc}", code="local_route_failed", phase="resolving"
        ) from exc
    finally:
        sock.close()
    try:
        return validate_loopback_ipv4(candidate)
    except CertificateError as exc:
        raise CaptureError(
            f"local route address {candidate!r} is not a usable non-loopback IPv4; pass --listen-ip",
            code="local_route_failed", phase="resolving",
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
    """Restore a previous crashed/armed capture; idempotent when already clean.

    When hosts is verified clean, services retained by a failed cleanup in this
    same process are stopped as well.  A separate cleanup process cannot own
    those sockets, but the same order still applies: verify hosts, then stop.
    """
    if os.name != "nt":
        raise CaptureError(
            "built-in capture is supported on Windows only", code="not_windows", phase="cleanup"
        )
    home = capture_home()
    state_file = home / "state.json"
    result_file = _result_path(home)
    if not state_file.exists():
        active = active_api_mappings(_hosts_text(), API_HOST)
        if active:
            raise CaptureError(
                "hosts maps the API host but no capture state exists; restore hosts manually or with the other tool first",
                code="external_api_mapping", phase="cleanup", hosts_clean=False,
                cleanup_complete=False,
            )
        # No active API mapping exists, so stopping a relay kept from this
        # process cannot create a black hole.  (Normally this list is empty.)
        _stop_retained_services(log)
        _cleanup_private_files(home)
        log("[capture] no active capture state; nothing to restore.")
        return {"cleaned": False, "hosts_clean": True}
    result, hosts_clean = _disarm_with_helper(home, log)
    if not hosts_clean:
        detail = "" if result is None else f": {result.get('error', 'hosts still mapped')}"
        raise CaptureError(
            "could not restore hosts/certificate automatically"
            + detail
            + f"; state kept at {state_file}. Retry `python -m hd2bluecoin cleanup`.",
            code="hosts_cleanup_failed", phase="cleanup", hosts_clean=False,
            cert_removed=False if result is not None else None, cleanup_complete=False,
        )
    # Hosts is verified clean: safe to stop a relay retained from this process
    # even if removing the CA still needs another attempt.
    _stop_retained_services(log)
    if not result or not result.get("ok"):
        detail = "" if not result else str(result.get("error", "certificate removal failed"))
        raise CaptureError(
            "hosts is clean, but local CA removal did not verify: "
            + detail
            + ". State kept; retry `python -m hd2bluecoin cleanup`.",
            code="certificate_cleanup_failed", phase="cleanup", hosts_clean=True,
            cert_removed=bool(result and result.get("cert_removed")), cleanup_complete=False,
        )
    # Hosts is verified clean and the CA is removed; safe to drop private files.
    _cleanup_private_files(home)
    log("[capture] stale capture cleaned: hosts restored, local CA trust removed.")
    return {"cleaned": True, "hosts_clean": True, "helper": result}


def capture_session(
    *,
    timeout: float = 180.0,
    launch_game: bool = False,
    listen_ip: str | None = None,
    crl_port: int | None = None,
    log=print,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    drain_seconds: float = DEFAULT_DRAIN_SECONDS,
) -> CaptureResult:
    """Arm local capture, wait for a live session token, fully restore.

    ``progress`` receives ``CaptureEvent`` objects on the calling (worker)
    thread; exceptions raised by the callback are ignored.  ``cancel_event`` is
    checked cooperatively at safe boundaries and while waiting.  Cancellation
    never skips cleanup and never returns a token unless cleanup verified.
    """
    started = time.monotonic()

    def emit(phase: str, message: str, **data: Any) -> None:
        if progress is None:
            return
        try:
            progress(CaptureEvent(phase=phase, message=message, data=dict(data)))
        except Exception:
            pass

    try:
        token, relay_drain = _capture_session_impl(
            timeout=timeout, launch_game=launch_game, listen_ip=listen_ip,
            crl_port=crl_port, log=log, emit=emit, cancel_event=cancel_event,
            drain_seconds=drain_seconds,
        )
    except CaptureError as exc:
        emit(
            "error", str(exc), code=exc.code, error_phase=exc.phase,
            hosts_clean=exc.hosts_clean, cert_removed=exc.cert_removed,
            cleanup_complete=exc.cleanup_complete,
        )
        raise
    except KeyboardInterrupt:
        emit("error", "capture interrupted", code="cancelled", cleanup_complete=None)
        raise
    elapsed = round(time.monotonic() - started, 3)
    relay_drain = relay_drain or {}
    drain_ok = bool(
        relay_drain.get("drained")
        or (
            relay_drain.get("connections_force_closed") == 0
            and (relay_drain.get("graceful_closed") or 0) > 0
        )
    )
    emit(
        "complete", "capture succeeded; hosts verified clean, CA removed, relay drained and stopped",
        elapsed_seconds=elapsed,
        drain_complete=drain_ok,
        drain_seconds=relay_drain.get("waited_seconds"),
        drain_force_closed=relay_drain.get("connections_force_closed"),
        drain_graceful_closed=relay_drain.get("graceful_closed"),
    )
    return CaptureResult(
        token=token, hosts_clean=True, cert_removed=True, elapsed_seconds=elapsed, phase="complete",
        drain_complete=drain_ok,
        drain_seconds=relay_drain.get("waited_seconds"),
        drain_force_closed=relay_drain.get("connections_force_closed"),
        drain_graceful_closed=relay_drain.get("graceful_closed"),
    )


def _capture_session_impl(
    *, timeout: float, launch_game: bool, listen_ip: str | None, crl_port: int | None,
    log, emit, cancel_event: threading.Event | None, drain_seconds: float,
) -> tuple[str, dict | None]:
    def cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    if os.name != "nt":
        raise CaptureError(
            "built-in capture is supported on Windows only", code="not_windows",
            phase="prepare", cleanup_complete=True,
        )
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not (5 <= float(timeout) <= 1800):
        raise CaptureError(
            "capture timeout must be between 5 and 1800 seconds", code="invalid_timeout",
            phase="prepare", cleanup_complete=True,
        )
    if (
        not isinstance(drain_seconds, (int, float)) or isinstance(drain_seconds, bool)
        or not (0 <= float(drain_seconds) <= 300)
    ):
        raise CaptureError(
            "relay drain grace must be between 0 and 300 seconds", code="invalid_drain_grace",
            phase="prepare", cleanup_complete=True,
        )
    if cancelled():
        raise CaptureError(
            "capture was cancelled before starting; nothing was changed.", code="cancelled",
            phase="prepare", hosts_clean=True, cert_removed=True, cleanup_complete=True,
        )
    emit("preparing", "preparing local capture")
    home = capture_home()
    home.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home, 0o700)
    except OSError:
        pass

    # Recover from an earlier crash before inspecting/resolving anything.
    if (home / "state.json").exists():
        log("[capture] found previous capture state; restoring first ...")
        emit("stale_cleanup", "restoring a previous capture state before starting")
        cleanup_stale_capture(log=log)
        if cancelled():
            raise CaptureError(
                "capture was cancelled after restoring the previous state; nothing else was changed.",
                code="cancelled", phase="prepare", hosts_clean=True, cert_removed=True,
                cleanup_complete=True,
            )
    else:
        active = active_api_mappings(_hosts_text(), API_HOST)
        if active:
            raise CaptureError(
                "hosts already contains an active mapping for the API host: "
                + active[0].strip()
                + ". Restore it before using built-in capture.",
                code="external_api_mapping", phase="prepare", hosts_clean=False,
                cleanup_complete=False,
            )
        _cleanup_private_files(home)

    # Resolve the real origin BEFORE modifying hosts. This is essential.
    emit("resolving", "resolving the real API address and local route before hosts is changed")
    origin_ips = resolve_origin_ips(API_HOST)
    if listen_ip:
        try:
            ip = validate_loopback_ipv4(listen_ip)
        except CertificateError as exc:
            raise CaptureError(
                str(exc), code="invalid_listen_ip", phase="prepare", cleanup_complete=True
            ) from exc
    else:
        ip = local_ip_for_route(origin_ips[0])
    if cancelled():
        raise CaptureError(
            "capture was cancelled before certificates were prepared; nothing was changed.",
            code="cancelled", phase="prepare", hosts_clean=True, cert_removed=True,
            cleanup_complete=True,
        )

    emit("certificates", "generating ephemeral CA, leaf, CRL and private state")
    try:
        crl_p = pick_crl_port(crl_port)
        cert_dir = home / "certs"
        meta = generate_capture_certs(cert_dir, host=API_HOST, crl_port=crl_p)
    except (CertificateError, OSError) as exc:
        _cleanup_private_files(home)
        raise CaptureError(
            f"could not prepare capture certificates: {exc}", code="certificate_prepare_failed",
            phase="certificates", cleanup_complete=True,
        ) from exc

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
    if cancelled():
        _cleanup_private_files(home)
        raise CaptureError(
            "capture was cancelled before local services were started; nothing was changed.",
            code="cancelled", phase="starting", hosts_clean=True, cert_removed=True,
            cleanup_complete=True,
        )

    proxy: CaptureProxyServer | None = None
    crl_server: CRLServer | None = None
    token: str | None = None
    failure: CaptureError | None = None
    interrupted = False
    armed = False
    arm_not_started = False
    disarm_result: dict | None = None
    relay_drain: dict | None = None
    hosts_clean = False
    failed_cleanup = False
    try:
        try:
            # The elevated helper MUST run before any non-loopback listener is
            # bound.  A frozen exe creates its narrow firewall allow rule there;
            # binding first would make Windows show the prompt before the rule
            # exists.  Everything after a successful arm is inside this
            # try/finally, so a service-start failure still disarms hosts/CA.
            log(
                "[capture] requesting one UAC elevation for a minimal Windows Firewall "
                "allow rule (this exe, inbound TCP 443), temporary hosts mapping, and local CA trust ..."
            )
            emit(
                "arming",
                "requesting one UAC elevation to allow this executable through Windows Firewall "
                "(TCP 443 inbound only), map the API host locally, and trust the temporary local CA",
            )
            try:
                arm_result = run_privileged_helper("arm", state_file=state_file, result_file=result_file)
            except ElevationNotStarted as exc:
                # Proven: the elevated process never started.  We still check
                # hosts independently in cleanup before skipping the helper.
                arm_not_started = True
                failure = CaptureError(
                    f"arming was not authorized: {exc}", code="arm_not_authorized", phase="arming",
                )
            except ElevationError as exc:
                failure = CaptureError(
                    f"arming was not authorized: {exc}", code="arm_not_authorized", phase="arming",
                )
            except Exception as exc:
                failure = CaptureError(
                    f"arming helper failed: {type(exc).__name__}: {exc}", code="arm_failed", phase="arming",
                )
            else:
                if not arm_result.get("ok"):
                    failure = CaptureError(
                        "arming helper failed: " + str(arm_result.get("error", "unknown error")),
                        code="arm_failed", phase="arming",
                    )
                else:
                    # Mark armed before any fallible post-arm step so the
                    # finally block always restores hosts/CA on partial startup.
                    armed = True
                    state["phase"] = "armed"
                    state["armed_at"] = _now_iso()
                    _write_state(state_file, state)
                    if arm_result.get("firewall_rule_added"):
                        log(
                            "[capture] minimal Windows Firewall allow rule ready for this executable: "
                            "inbound TCP 443 only (kept after capture; remove it with the documented command)."
                        )
            if failure is None:
                log(f"[capture] armed. hosts now maps {API_HOST} -> {ip}; CA trust installed for this session.")
                emit("starting", "starting the loopback CRL server and local TLS relay after arming")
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
                    # The finally block restores hosts and local CA trust.  The
                    # narrow firewall rule deliberately persists, matching the
                    # one-time authorization Windows would otherwise prompt for.
                    failure = CaptureError(
                        f"could not start local capture services on {ip}: {exc}. "
                        "Ensure port 443 is free and the listen IP is local; hosts and certificate trust "
                        "will be restored (the narrow firewall allow rule is kept).",
                        code="services_start_failed", phase="starting",
                    )
                else:
                    log(f"[capture] local CRL: http://127.0.0.1:{crl_p}/ca.crl")
                    log(f"[capture] local TLS relay listening: {ip}:443 -> {', '.join(origin_ips)}:443 (verified TLS)")
                    emit(
                        "armed",
                        "armed: click Open game (or restart the game yourself) and sign in with the test account",
                        timeout=float(timeout),
                    )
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
                    emit("waiting", "waiting for the game to make a new request through the local relay", timeout=float(timeout))
                    deadline = time.monotonic() + float(timeout)
                    while time.monotonic() < deadline:
                        if cancelled():
                            break
                        remaining = max(0.0, min(0.25, deadline - time.monotonic()))
                        token = proxy.wait_for_token(remaining)
                        if token:
                            break
                    if token is not None:
                        emit("captured", "observed a Stingray session token (value withheld)")
        except KeyboardInterrupt:
            interrupted = True
            token = proxy.token if proxy is not None else None
            log("[capture] interrupted; restoring network before exiting.")
        except CaptureError as exc:
            if failure is None:
                failure = exc
        except Exception as exc:
            if failure is None:
                failure = CaptureError(
                    f"capture failed unexpectedly: {type(exc).__name__}: {exc}",
                    code="capture_failed", phase="capturing",
                )
    finally:
        emit("cleanup", "restoring hosts first, then removing local CA trust and stopping services")
        try:
            disarm_result = None
            hosts_clean = False
            if not armed and arm_not_started:
                # Trusted evidence: no elevated process was ever created, so our
                # CA was never installed and hosts was never modified by us.
                # Confirm hosts is still clean; only then skip a redundant UAC.
                try:
                    text = _hosts_text()
                    if not active_api_mappings(text, API_HOST) and HOSTS_MARKER not in text:
                        disarm_result = {
                            "ok": True, "action": "disarm", "hosts_clean": True,
                            "cert_removed": True, "hosts_modified": False,
                            "cert_installed": False, "active_mappings_remaining": 0,
                        }
                        hosts_clean = True
                        log("[capture] elevation was not started and hosts is verified clean; no cleanup UAC needed.")
                except CaptureError:
                    pass
            if not hosts_clean:
                disarm_result, hosts_clean = _disarm_with_helper(home, log)
        except Exception as exc:
            log(f"[capture] cleanup helper error: {type(exc).__name__}: {exc}")
            disarm_result, hosts_clean = None, False

        if not hosts_clean:
            failed_cleanup = True
            _retain_services(proxy, crl_server)
            log(
                "[capture] CRITICAL: hosts restore did not verify. The local relay is intentionally "
                "left running in this process to avoid a network black hole. Fix hosts (retry cleanup) "
                "before terminating this process."
            )
        else:
            if proxy is not None:
                try:
                    report = proxy.stop(grace=float(drain_seconds))
                    if isinstance(report, dict):
                        relay_drain = report
                        log(
                            "[capture] relay drain: drained=%s waited=%.3fs "
                            "graceful_closed=%s force_closed=%s (hosts and CA already restored)"
                            % (
                                report.get("drained"),
                                float(report.get("waited_seconds", 0.0)),
                                report.get("graceful_closed"),
                                report.get("connections_force_closed"),
                            )
                        )
                except Exception as exc:
                    log(f"[capture] relay stop error: {type(exc).__name__}: {exc}")
            if crl_server is not None:
                try:
                    crl_server.stop()
                except Exception as exc:
                    log(f"[capture] CRL stop error: {type(exc).__name__}: {exc}")
            cert_removed = bool(disarm_result and disarm_result.get("cert_removed"))
            if cert_removed:
                _cleanup_private_files(home)
                log("[capture] cleanup complete: hosts verified clean, local CA removed, relay drained/stopped.")
            else:
                detail = "" if not disarm_result else str(disarm_result.get("error", ""))
                log(
                    "[capture] WARNING: hosts restored and relay stopped, but local CA removal did not verify"
                    + (f" ({detail})" if detail else "")
                    + ". State retained; run `python -m hd2bluecoin cleanup`.",
                )

    if failure is None:
        if failed_cleanup:
            failure = CaptureError(
                "hosts cleanup failed; relay left running. Retry `python -m hd2bluecoin cleanup`.",
                code="hosts_cleanup_failed", phase="cleanup", hosts_clean=False,
                cert_removed=False, cleanup_complete=False,
            )
        elif not disarm_result or not disarm_result.get("ok"):
            failure = CaptureError(
                "captured session was not returned because local CA cleanup was incomplete; "
                "run `python -m hd2bluecoin cleanup` and retry capture.",
                code="certificate_cleanup_failed", phase="cleanup", hosts_clean=True,
                cert_removed=False, cleanup_complete=False,
            )
        elif token is None:
            if interrupted or cancelled():
                failure = CaptureError(
                    "capture was cancelled before a Stingray session token was observed; "
                    "hosts and local trust were cleaned up.",
                    code="cancelled", phase="waiting", hosts_clean=True, cert_removed=True,
                    cleanup_complete=True,
                )
            else:
                failure = CaptureError(
                    "capture timed out or was interrupted before a Stingray session token was observed; "
                    "hosts and local trust were cleaned up.",
                    code="timeout", phase="waiting", hosts_clean=True, cert_removed=True,
                    cleanup_complete=True,
                )
    else:
        if failed_cleanup:
            failure = CaptureError(
                f"{failure}; additionally, hosts cleanup failed and the local relay is intentionally left running. "
                "Retry `python -m hd2bluecoin cleanup`.",
                code="hosts_cleanup_failed", phase="cleanup", hosts_clean=False,
                cert_removed=False, cleanup_complete=False, detail=failure.code,
            )
        elif not disarm_result or not disarm_result.get("ok"):
            failure = CaptureError(
                f"{failure}; additionally, local CA cleanup did not verify. "
                "Run `python -m hd2bluecoin cleanup` and retry capture.",
                code="certificate_cleanup_failed", phase="cleanup", hosts_clean=True,
                cert_removed=False, cleanup_complete=False, detail=failure.code,
            )
        else:
            failure.hosts_clean = True
            failure.cert_removed = True
            failure.cleanup_complete = True
    if failure is not None:
        raise failure
    assert token is not None
    return token, relay_drain


def capture_token(
    *,
    timeout: float = 180.0,
    launch_game: bool = False,
    listen_ip: str | None = None,
    crl_port: int | None = None,
    log=print,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    drain_seconds: float = DEFAULT_DRAIN_SECONDS,
) -> str:
    """Compatibility wrapper returning only the captured token."""
    return capture_session(
        timeout=timeout, launch_game=launch_game, listen_ip=listen_ip, crl_port=crl_port,
        log=log, progress=progress, cancel_event=cancel_event, drain_seconds=drain_seconds,
    ).token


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
