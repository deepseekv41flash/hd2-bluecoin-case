from __future__ import annotations

import ipaddress
import json
import socket
import ssl
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from hd2bluecoin import certs
from hd2bluecoin.constants import API_HOST
from hd2bluecoin.proxy import CaptureProxyServer, TokenScanner


class CertificateTests(unittest.TestCase):
    def test_generate_ephemeral_ca_leaf_crl(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-cert-") as td:
            out = Path(td) / "certs"
            meta = certs.generate_capture_certs(out, host=API_HOST, crl_port=18081)
            self.assertEqual(meta["host"], API_HOST)
            self.assertEqual(meta["crl_port"], 18081)
            self.assertEqual(len(meta["ca_thumbprint_sha1"]), 40)
            names = {p.name for p in out.iterdir()}
            self.assertIn("server.key", names)
            self.assertIn("server.pem", names)
            self.assertIn("anchor.cer", names)
            self.assertIn("ca.crl", names)
            self.assertFalse(any("ca.key" in name or "ca_key" in name for name in names))
            ca = x509.load_pem_x509_certificate((out / "anchor.pem").read_bytes())
            leaf = x509.load_pem_x509_certificate((out / "server.pem").read_bytes())
            self.assertTrue(ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
            self.assertFalse(leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
            san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            self.assertEqual(san.get_values_for_type(x509.DNSName), [API_HOST])
            eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            self.assertIn(ExtendedKeyUsageOID.SERVER_AUTH, eku)
            self.assertEqual(leaf.issuer, ca.subject)
            cdp = leaf.extensions.get_extension_for_class(x509.CRLDistributionPoints).value
            url = cdp[0].full_name[0].value
            self.assertEqual(url, "http://127.0.0.1:18081/ca.crl")
            ca_cdp = ca.extensions.get_extension_for_class(x509.CRLDistributionPoints).value
            self.assertEqual(ca_cdp[0].full_name[0].value, "http://127.0.0.1:18081/ca.crl")
            crl = x509.load_der_x509_crl((out / "ca.crl").read_bytes())
            self.assertEqual(crl.issuer, ca.subject)
            ca.public_key().verify(
                leaf.signature, leaf.tbs_certificate_bytes,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            # The CA private key was never serialized; only the leaf key exists.
            key_pem = (out / "server.key").read_bytes()
            self.assertIn(b"PRIVATE KEY", key_pem)

    def test_pick_crl_port_and_listen_ip_validation(self) -> None:
        self.assertEqual(certs.validate_loopback_ipv4("192.168.1.10"), "192.168.1.10")
        for bad in ("127.0.0.1", "0.0.0.0", "not-an-ip", "::1"):
            with self.subTest(bad=bad):
                with self.assertRaises(certs.CertificateError):
                    certs.validate_loopback_ipv4(bad)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            used = sock.getsockname()[1]
            with self.assertRaises(certs.CertificateError):
                certs.pick_crl_port(used)
        finally:
            sock.close()
        self.assertGreaterEqual(certs.pick_crl_port(), 1)


class TokenScannerTests(unittest.TestCase):
    def test_scanner_handles_split_headers_and_requires_stingray(self) -> None:
        fake = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/scanner"))
        got: list[str] = []
        scanner = TokenScanner(got.append)
        header = (
            "POST /api/Operation/Mission/ActivityV2 HTTP/1.1\r\n"
            "Host: api.live.prod.thehelldiversgame.com\r\n"
            "User-Agent: Stingray WIN64 : synthetic-test\r\n"
            "Authorization: session " + fake + "\r\n\r\n"
        ).encode()
        for i in range(0, len(header), 7):
            scanner.feed(header[i : i + 7])
        self.assertTrue(scanner.found)
        self.assertEqual(got, [fake])
        # Subsequent chunks cannot report a second token from the same stream.
        scanner.feed(header)
        self.assertEqual(got, [fake])

    def test_scanner_ignores_non_game_and_non_uuid_auth(self) -> None:
        fake = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/scanner-ignore"))
        got: list[str] = []
        for text in (
            "GET / HTTP/1.1\r\nUser-Agent: python-test\r\nAuthorization: session " + fake + "\r\n\r\n",
            "GET / HTTP/1.1\r\nUser-Agent: Stingray\r\nAuthorization: Session 0\r\n\r\n",
            "GET / HTTP/1.1\r\nUser-Agent: Stingray\r\nAuthorization: Bearer x\r\n\r\n",
        ):
            scanner = TokenScanner(got.append)
            scanner.feed(text.encode())
            self.assertFalse(scanner.found)
        self.assertEqual(got, [])


class RelayIntegrationTests(unittest.TestCase):
    def test_real_tls_relay_captures_token_and_forwards_bytes_unchanged(self) -> None:
        fake = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/relay-token"))
        with tempfile.TemporaryDirectory(prefix="hd2bc-relay-") as td:
            cert_dir = Path(td) / "certs"
            meta = certs.generate_capture_certs(cert_dir, host=API_HOST, crl_port=18082)
            upstream_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            upstream_ctx.load_cert_chain(meta["server_pem"], meta["server_key"])
            upstream_ctx.maximum_version = ssl.TLSVersion.TLSv1_2
            upstream_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            upstream_sock.bind(("127.0.0.1", 0))
            upstream_sock.listen(4)
            upstream_port = upstream_sock.getsockname()[1]
            received: list[bytes] = []
            response_body = b'{"synthetic":"relay-ok"}'

            def upstream_loop() -> None:
                conn, _ = upstream_sock.accept()
                try:
                    with upstream_ctx.wrap_socket(conn, server_side=True) as tls:
                        buf = b""
                        while b"\r\n\r\n" not in buf:
                            chunk = tls.recv(4096)
                            if not chunk:
                                break
                            buf += chunk
                        head, _, rest = buf.partition(b"\r\n\r\n")
                        length = 0
                        for line in head.split(b"\r\n"):
                            if line.lower().startswith(b"content-length:"):
                                length = int(line.split(b":", 1)[1].strip())
                        while len(rest) < length:
                            chunk = tls.recv(4096)
                            if not chunk:
                                break
                            rest += chunk
                        received.append(head + b"\r\n\r\n" + rest)
                        tls.sendall(
                            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                            b"Content-Length: " + str(len(response_body)).encode()
                            + b"\r\nConnection: close\r\n\r\n" + response_body
                        )
                finally:
                    upstream_sock.close()

            up_thread = threading.Thread(target=upstream_loop, daemon=True)
            up_thread.start()
            proxy_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            proxy_sock.bind(("127.0.0.1", 0))
            proxy_port = proxy_sock.getsockname()[1]
            proxy_sock.close()
            trusted_ctx = ssl.create_default_context(cafile=meta["anchor_pem"])
            logs: list[str] = []
            got: list[str] = []
            proxy = CaptureProxyServer(
                listen_ip="127.0.0.1", listen_port=proxy_port,
                certfile=meta["server_pem"], keyfile=meta["server_key"],
                origin_ips=["127.0.0.1"], upstream_port=upstream_port,
                upstream_context=trusted_ctx, on_token=got.append, on_log=logs.append,
            )
            proxy.start()
            try:
                body = b'{"synthetic":"activity-body"}'
                request = (
                    b"POST /api/Operation/Mission/ActivityV2 HTTP/1.1\r\n"
                    b"Host: api.live.prod.thehelldiversgame.com\r\n"
                    b"User-Agent: Stingray WIN64 : synthetic-relay-test\r\n"
                    b"Authorization: session " + fake.encode() + b"\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                    b"Connection: close\r\n\r\n" + body
                )
                raw = socket.create_connection(("127.0.0.1", proxy_port), timeout=5)
                with trusted_ctx.wrap_socket(raw, server_hostname=API_HOST) as client:
                    client.sendall(request)
                    resp = b""
                    while True:
                        chunk = client.recv(65536)
                        if not chunk:
                            break
                        resp += chunk
                self.assertIn(b"200 OK", resp)
                self.assertIn(response_body, resp)
                self.assertEqual(len(received), 1)
                self.assertEqual(received[0], request)
                self.assertEqual(got, [fake])
                self.assertEqual(proxy.wait_for_token(1), fake)
                self.assertEqual(proxy.tunnels, 1)
                self.assertTrue(any("captured Stingray" in line for line in logs))
                self.assertFalse(any(fake in line for line in logs))
            finally:
                proxy.stop()
                up_thread.join(timeout=3)


class RelayDrainTests(unittest.TestCase):
    def _start_paused_relay(self, td: str, *, crl_port: int) -> dict:
        cert_dir = Path(td) / "certs"
        meta = certs.generate_capture_certs(cert_dir, host=API_HOST, crl_port=crl_port)
        upstream_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        upstream_ctx.load_cert_chain(meta["server_pem"], meta["server_key"])
        upstream_ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        upstream_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        upstream_sock.bind(("127.0.0.1", 0))
        upstream_sock.listen(4)
        upstream_port = upstream_sock.getsockname()[1]
        release = threading.Event()
        request_received = threading.Event()
        response_body = b'{"synthetic":"drained-ok"}'
        response = (
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
            + str(len(response_body)).encode() + b"\r\nConnection: keep-alive\r\n\r\n" + response_body
        )

        def upstream_loop() -> None:
            try:
                conn, _ = upstream_sock.accept()
                with conn:
                    with upstream_ctx.wrap_socket(conn, server_side=True) as tls:
                        buf = b""
                        while b"\r\n\r\n" not in buf:
                            chunk = tls.recv(4096)
                            if not chunk:
                                return
                            buf += chunk
                        head, _, rest = buf.partition(b"\r\n\r\n")
                        length = 0
                        for line in head.split(b"\r\n"):
                            if line.lower().startswith(b"content-length:"):
                                length = int(line.split(b":", 1)[1].strip())
                        while len(rest) < length:
                            chunk = tls.recv(4096)
                            if not chunk:
                                return
                            rest += chunk
                        request_received.set()
                        release.wait(5)
                        tls.sendall(response)
                        # Keep the upstream half open until the client closes,
                        # mimicking an idle keep-alive connection.
                        try:
                            while tls.recv(4096):
                                pass
                        except (OSError, ssl.SSLError):
                            pass
            except (OSError, ssl.SSLError):
                pass
            finally:
                upstream_sock.close()

        up_thread = threading.Thread(target=upstream_loop, daemon=True)
        up_thread.start()
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        proxy_port = probe.getsockname()[1]
        probe.close()
        trusted_ctx = ssl.create_default_context(cafile=meta["anchor_pem"])
        proxy = CaptureProxyServer(
            listen_ip="127.0.0.1", listen_port=proxy_port,
            certfile=meta["server_pem"], keyfile=meta["server_key"],
            origin_ips=["127.0.0.1"], upstream_port=upstream_port,
            upstream_context=trusted_ctx,
        )
        proxy.start()
        return {
            "proxy": proxy, "proxy_port": proxy_port, "trusted_ctx": trusted_ctx,
            "release": release, "request_received": request_received,
            "response_body": response_body, "up_thread": up_thread,
        }

    @staticmethod
    def _read_keepalive_response(tls: ssl.SSLSocket, expected_body: bytes) -> bytes:
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = tls.recv(65536)
            if not chunk:
                break
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":", 1)[1].strip())
        while len(rest) < length:
            chunk = tls.recv(65536)
            if not chunk:
                break
            rest += chunk
        return head + b"\r\n\r\n" + rest

    def test_stop_grace_keeps_accepted_tunnel_until_peer_closes(self) -> None:
        fake = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/drain-graceful"))
        with tempfile.TemporaryDirectory(prefix="hd2bc-drain-") as td:
            fx = self._start_paused_relay(td, crl_port=18083)
            proxy = fx["proxy"]
            client = None
            stopper = None
            reports: list[dict] = []
            try:
                body = b'{}'
                request = (
                    b"POST /api/Operation/Mission/ActivityV2 HTTP/1.1\r\n"
                    b"Host: api.live.prod.thehelldiversgame.com\r\n"
                    b"User-Agent: Stingray WIN64 : synthetic-drain-test\r\n"
                    b"Authorization: session " + fake.encode() + b"\r\n"
                    b"Content-Length: 2\r\nConnection: keep-alive\r\n\r\n" + body
                )
                raw = socket.create_connection(("127.0.0.1", fx["proxy_port"]), timeout=5)
                client = fx["trusted_ctx"].wrap_socket(raw, server_hostname=API_HOST)
                client.settimeout(5)
                client.sendall(request)
                self.assertTrue(fx["request_received"].wait(3))
                self.assertEqual(proxy.open_connections, 1)
                stopper = threading.Thread(target=lambda: reports.append(proxy.stop(grace=5.0)), daemon=True)
                stopper.start()
                self.assertTrue(proxy._accept_stop.wait(1.0))
                self.assertIsNotNone(proxy._accept_thread)
                proxy._accept_thread.join(2.0)
                self.assertFalse(proxy._accept_thread.is_alive(), "listener should be closed while draining")
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                    probe.settimeout(1.0)
                    self.assertNotEqual(probe.connect_ex(("127.0.0.1", fx["proxy_port"])), 0)
                self.assertTrue(stopper.is_alive(), "existing tunnel should still be relayed during grace")
                fx["release"].set()
                response = self._read_keepalive_response(client, fx["response_body"])
                self.assertIn(b"200 OK", response)
                self.assertIn(fx["response_body"], response)
                self.assertTrue(stopper.is_alive(), "idle keep-alive peer still controls tunnel lifetime")
                client.close()
                client = None
                stopper.join(3.0)
                self.assertFalse(stopper.is_alive())
                self.assertEqual(len(reports), 1)
                self.assertTrue(reports[0]["drained"])
                self.assertEqual(reports[0]["connections_force_closed"], 0)
                self.assertEqual(proxy.open_connections, 0)
            finally:
                fx["release"].set()
                if client is not None:
                    client.close()
                if stopper is not None:
                    stopper.join(3.0)
                if stopper is not None and stopper.is_alive():
                    proxy.stop(grace=0.0)
                    stopper.join(1.0)
                if not reports:
                    proxy.stop(grace=0.0)
                fx["up_thread"].join(3.0)

    def test_stop_after_grace_closes_with_tls_close_notify(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-drain-force-") as td:
            fx = self._start_paused_relay(td, crl_port=18084)
            proxy = fx["proxy"]
            client = None
            try:
                raw = socket.create_connection(("127.0.0.1", fx["proxy_port"]), timeout=5)
                client = fx["trusted_ctx"].wrap_socket(raw, server_hostname=API_HOST)
                client.settimeout(5)
                client.sendall(
                    b"POST /api/Operation/Mission/ActivityV2 HTTP/1.1\r\n"
                    b"Host: api.live.prod.thehelldiversgame.com\r\nContent-Length: 2\r\n"
                    b"Connection: keep-alive\r\n\r\n{}"
                )
                self.assertTrue(fx["request_received"].wait(3))
                self.assertEqual(proxy.open_connections, 1)
                report = proxy.stop(grace=0.2)
                self.assertFalse(report["drained"])
                self.assertEqual(report["grace_seconds"], 0.2)
                self.assertGreaterEqual(report["waited_seconds"], 0.15)
                self.assertLess(report["waited_seconds"], 4.0)
                self.assertEqual(report["connections_force_closed"], 0)
                self.assertGreaterEqual(report["graceful_closed"], 1)
                try:
                    leftovers = client.recv(1)
                except (OSError, ssl.SSLError):
                    leftovers = b""
                self.assertEqual(leftovers, b"")
            finally:
                fx["release"].set()
                if client is not None:
                    client.close()
                proxy.stop(grace=0.0)
                fx["up_thread"].join(3.0)



if __name__ == "__main__":
    unittest.main()
