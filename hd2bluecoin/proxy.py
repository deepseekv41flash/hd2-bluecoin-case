"""Loopback CRL server and local TLS relay used by built-in token capture.

The relay terminates TLS for the game using an ephemeral CA-signed leaf, reads
plaintext HTTP requests only to extract the session UUID from Stingray's
Authorization header, and forwards every byte unchanged over a separately
verified TLS connection to the real API host. It never proxies other hosts and
does not write request or response bodies.
"""

from __future__ import annotations

import math
import re
import socket
import ssl
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .constants import API_HOST

AUTH_HEADER_RE = re.compile(
    rb"(?im)^authorization:[ \t]*session[ \t]+([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})[ \t]*\r?$"
)
TAIL_LIMIT = 8192
# Short socket timeouts let relay threads wake up to notice stop().  They also
# bound the wait for a peer's close_notify during the graceful TLS teardown.
RELAY_POLL_SECONDS = 0.5
TLS_CLOSE_NOTIFY_TIMEOUT = 0.75
GRACEFUL_STOP_WAIT_SECONDS = 2.5


class CaptureProxyError(RuntimeError):
    pass


class TokenScanner:
    """Streaming plaintext HTTP request scanner; never stores request bodies."""

    def __init__(self, on_token, *, api_host: str = API_HOST) -> None:
        self._on_token = on_token
        self._api_host = api_host
        self._tail = b""
        self.found = False
        self._lock = threading.Lock()

    def feed(self, chunk: bytes) -> None:
        if self.found or not chunk:
            return
        window = self._tail + chunk
        # Only game-client requests carry the Stingray UA. Requiring it in the
        # same header window avoids treating unrelated local HTTP clients as
        # the game's credential source.
        if b"stingray" in window.lower():
            for match in AUTH_HEADER_RE.finditer(window):
                raw = match.group(1).decode("ascii")
                try:
                    token = str(uuid.UUID(raw))
                except ValueError:
                    continue
                with self._lock:
                    if self.found:
                        return
                    self.found = True
                self._on_token(token)
                return
        self._tail = window[-TAIL_LIMIT:]


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class CRLServer:
    """Serve an empty DER CRL on 127.0.0.1 for Schannel revocation checks."""

    def __init__(self, crl_path: str | Path, port: int) -> None:
        self.crl_path = Path(crl_path)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
                if self.path.split("?", 1)[0] not in ("/ca.crl", "/ca.crl.der"):
                    self.send_error(404)
                    return
                try:
                    data = outer.crl_path.read_bytes()
                except OSError:
                    self.send_error(503)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/pkix-crl")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):  # noqa: A002
                return

        self.httpd = _QuietThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="capture-crl", daemon=False)
        self.port = int(port)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
        finally:
            self.httpd.server_close()
            self.thread.join(timeout=3)


class CaptureProxyServer:
    """MITM TLS relay with SNI restriction and built-in token extraction."""

    def __init__(
        self,
        *,
        listen_ip: str,
        certfile: str | Path,
        keyfile: str | Path,
        origin_ips: list[str] | tuple[str, ...],
        listen_port: int = 443,
        upstream_port: int = 443,
        api_host: str = API_HOST,
        upstream_context: ssl.SSLContext | None = None,
        on_token=None,
        on_log=None,
        handshake_timeout: float = 10.0,
    ) -> None:
        if not origin_ips:
            raise CaptureProxyError("no upstream origin IPs supplied")
        self.listen_ip = listen_ip
        self.listen_port = int(listen_port)
        self.upstream_port = int(upstream_port)
        self.api_host = api_host
        self.origin_ips = tuple(origin_ips)
        self._on_token_cb = on_token
        self._on_log = on_log or (lambda _message: None)
        self._handshake_timeout = handshake_timeout
        self._stop = threading.Event()
        self._accept_stop = threading.Event()
        self._stop_lock = threading.Lock()
        self._lock = threading.Lock()
        self._connections_zero = threading.Condition(self._lock)
        self._connections = 0
        self._active: set[socket.socket] = set()
        self._token: str | None = None
        self._token_event = threading.Event()
        self._token_lock = threading.Lock()
        self._accept_thread: threading.Thread | None = None
        self._listener: socket.socket | None = None
        self._tunnels = 0

        self._server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._server_ctx.load_cert_chain(str(certfile), str(keyfile))
        self._server_ctx.options |= ssl.OP_NO_TICKET
        self._server_ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        self._server_ctx.set_servername_callback(self._sni_callback)
        self._upstream_ctx = upstream_context or ssl.create_default_context()

    def _sni_callback(self, sslobj, server_name, initial_context):
        if server_name is not None and server_name.lower() != self.api_host.lower():
            raise ssl.SSLError(f"unexpected SNI: {server_name!r}")

    def _log(self, message: str) -> None:
        try:
            self._on_log(message)
        except Exception:
            pass

    def start(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((self.listen_ip, self.listen_port))
            listener.listen(128)
            listener.settimeout(0.5)
        except OSError:
            listener.close()
            raise
        self._listener = listener
        self._accept_thread = threading.Thread(target=self._accept_loop, name="capture-accept", daemon=False)
        self._accept_thread.start()

    def _track(self, sock: socket.socket) -> None:
        with self._lock:
            self._active.add(sock)

    def _untrack(self, sock: socket.socket) -> None:
        with self._lock:
            self._active.discard(sock)

    def _accept_loop(self) -> None:
        assert self._listener is not None
        while not self._stop.is_set() and not self._accept_stop.is_set():
            try:
                raw, _addr = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            # Registration is atomic with the draining decision: once stop()
            # starts closing the listener, a connection that raced with it is
            # rejected instead of being left untracked in a half-open state.
            with self._lock:
                if self._stop.is_set() or self._accept_stop.is_set():
                    try:
                        raw.close()
                    except OSError:
                        pass
                    break
                self._connections += 1
                self._active.add(raw)
            try:
                threading.Thread(
                    target=self._handle_client, args=(raw,), name="capture-conn", daemon=True
                ).start()
            except Exception:
                with self._lock:
                    self._active.discard(raw)
                    self._connections -= 1
                    if self._connections == 0:
                        self._connections_zero.notify_all()
                try:
                    raw.close()
                except OSError:
                    pass

    def _on_token(self, token: str) -> None:
        with self._token_lock:
            if self._token is not None:
                return
            self._token = token
        self._token_event.set()
        self._log("captured Stingray session token from encrypted traffic; value withheld")
        if self._on_token_cb:
            try:
                self._on_token_cb(token)
            except Exception:
                pass

    def wait_for_token(self, timeout: float) -> str | None:
        if self._token_event.wait(max(0.0, timeout)):
            return self._token
        return None

    @property
    def token(self) -> str | None:
        return self._token

    def _connect_upstream(self) -> ssl.SSLSocket:
        last_error: Exception | None = None
        raw: socket.socket | None = None
        for ip in self.origin_ips:
            try:
                raw = socket.create_connection((ip, self.upstream_port), timeout=self._handshake_timeout)
                break
            except OSError as exc:
                last_error = exc
                raw = None
        if raw is None:
            raise CaptureProxyError(f"cannot reach real upstream: {last_error}")
        raw.settimeout(self._handshake_timeout)
        try:
            return self._upstream_ctx.wrap_socket(raw, server_hostname=self.api_host)
        except Exception:
            raw.close()
            raise

    def _handle_client(self, raw: socket.socket) -> None:
        client_tls: ssl.SSLSocket | None = None
        upstream: ssl.SSLSocket | None = None
        try:
            raw.settimeout(self._handshake_timeout)
            client_tls = self._server_ctx.wrap_socket(raw, server_side=True)
            self._track(client_tls)
            client_tls.settimeout(RELAY_POLL_SECONDS)
            upstream = self._connect_upstream()
            upstream.settimeout(RELAY_POLL_SECONDS)
            self._track(upstream)
            with self._lock:
                self._tunnels += 1
            self._log("TLS relay established to verified upstream")
            self._relay(client_tls, upstream)
            if self._stop.is_set():
                # A hard shutdown of a live TLS socket shows up as a transport
                # error in the game (Error 56/7).  Tell both peers with a TLS
                # close_notify instead, so the game can reconnect via restored
                # direct DNS/hosts without treating the session as broken.
                self._graceful_tls_shutdown(client_tls, upstream)
        except (OSError, ssl.SSLError, CaptureProxyError) as exc:
            if not self._stop.is_set():
                self._log(f"connection ended before relay: {type(exc).__name__}")
        except Exception as exc:  # never let a connection kill the listener
            if not self._stop.is_set():
                self._log(f"connection error: {type(exc).__name__}")
        finally:
            for sock in (client_tls, upstream, raw):
                if sock is not None:
                    self._untrack(sock)
                    try:
                        sock.close()
                    except OSError:
                        pass
            with self._lock:
                self._connections -= 1
                if self._connections == 0:
                    self._connections_zero.notify_all()

    def _relay(self, client: ssl.SSLSocket, upstream: ssl.SSLSocket) -> None:
        scanner = TokenScanner(self._on_token, api_host=self.api_host)

        def client_to_upstream() -> None:
            try:
                while not self._stop.is_set():
                    try:
                        data = client.recv(65536)
                    except (
                        socket.timeout, TimeoutError, BlockingIOError,
                        ssl.SSLWantReadError, ssl.SSLWantWriteError,
                    ):
                        continue
                    if not data:
                        break
                    scanner.feed(data)
                    upstream.sendall(data)
            except (OSError, ssl.SSLError) as exc:
                if not self._stop.is_set() and not isinstance(exc, ssl.SSLError):
                    self._log(f"relay client->upstream ended: {type(exc).__name__}")
            finally:
                if not self._stop.is_set():
                    try:
                        upstream.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

        def upstream_to_client() -> None:
            try:
                while not self._stop.is_set():
                    try:
                        data = upstream.recv(65536)
                    except (
                        socket.timeout, TimeoutError, BlockingIOError,
                        ssl.SSLWantReadError, ssl.SSLWantWriteError,
                    ):
                        continue
                    if not data:
                        break
                    client.sendall(data)
            except (OSError, ssl.SSLError) as exc:
                if not self._stop.is_set() and not isinstance(exc, ssl.SSLError):
                    self._log(f"relay upstream->client ended: {type(exc).__name__}")
            finally:
                if not self._stop.is_set():
                    try:
                        client.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

        a = threading.Thread(target=client_to_upstream, name="capture-up", daemon=True)
        b = threading.Thread(target=upstream_to_client, name="capture-down", daemon=True)
        a.start()
        b.start()
        a.join()
        b.join()

    @staticmethod
    def _graceful_tls_shutdown(client: ssl.SSLSocket, upstream: ssl.SSLSocket) -> None:
        """Send TLS close_notify toward both peers, then release raw sockets."""
        for tls in (client, upstream):
            try:
                tls.settimeout(TLS_CLOSE_NOTIFY_TIMEOUT)
                raw = tls.unwrap()
            except (OSError, ssl.SSLError, ValueError):
                continue
            try:
                raw.close()
            except OSError:
                pass

    def stop(self, grace: float = 0.0) -> dict:
        """Stop accepting, optionally drain existing relays, then force-close.

        ``grace=0`` keeps the historical immediate stop.  With a positive
        grace, the listener closes first while already accepted tunnels keep
        forwarding both directions.  If the peer closes them in time this
        returns as soon as the last relay has ended.  At the deadline the
        remaining relays receive the usual shutdown; the returned report says
        whether that forced path was needed.  This method never blocks longer
        than the grace plus a bounded TLS close-notify window.
        """
        if (
            not isinstance(grace, (int, float))
            or isinstance(grace, bool)
            or not math.isfinite(float(grace))
            or float(grace) < 0
        ):
            raise ValueError("grace must be a finite non-negative number")
        grace = float(grace)
        with self._stop_lock:
            already_stopped = self._stop.is_set()
            started = time.monotonic()
            self._accept_stop.set()
            listener = self._listener
            if listener is not None:
                try:
                    listener.close()
                except OSError:
                    pass
            thread = self._accept_thread

            drained = already_stopped
            remaining = 0
            graceful_closed = 0
            if not already_stopped:
                deadline = started + grace
                with self._lock:
                    while self._connections > 0:
                        remaining_wait = deadline - time.monotonic()
                        if remaining_wait <= 0:
                            break
                        self._connections_zero.wait(timeout=remaining_wait)
                    remaining = self._connections
                    drained = remaining == 0
                # Only now, after the optional drain window, interrupt relays.
                self._stop.set()
                if remaining > 0:
                    # Let relay threads send close_notify and let both peers
                    # finish the TLS shutdown before any hard socket close.
                    close_deadline = time.monotonic() + GRACEFUL_STOP_WAIT_SECONDS
                    with self._lock:
                        while self._connections > 0:
                            left = close_deadline - time.monotonic()
                            if left <= 0:
                                break
                            self._connections_zero.wait(timeout=left)
                        after_graceful = self._connections
                    graceful_closed = max(0, remaining - after_graceful)
                    remaining = after_graceful
            if remaining > 0:
                with self._lock:
                    active = list(self._active)
                for sock in active:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    try:
                        sock.close()
                    except OSError:
                        pass
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=3)
            # Give handler finally-blocks a brief chance to finish cleanup,
            # without extending the grace window by another drain interval.
            if not drained:
                settle = time.monotonic() + 0.5
                with self._lock:
                    while self._connections > 0:
                        left = settle - time.monotonic()
                        if left <= 0:
                            break
                        self._connections_zero.wait(timeout=left)
            return {
                "drained": bool(drained),
                "grace_seconds": grace,
                "waited_seconds": round(time.monotonic() - started, 3),
                "connections_force_closed": int(remaining),
                "graceful_closed": int(graceful_closed),
            }

    @property
    def tunnels(self) -> int:
        with self._lock:
            return self._tunnels

    @property
    def open_connections(self) -> int:
        with self._lock:
            return self._connections
