"""Ephemeral local CA, TLS leaf, CRL and CDP helpers for built-in capture.

The CA key exists only in memory while a capture session is prepared. Only the
leaf private key, certificates, CRL and non-secret metadata are written under
the product's private capture directory. The CA certificate is trusted only
for the duration of a capture run and is removed during cleanup.

The CRL/CDP layout follows lessons from the author's MIT-licensed
hd2-proxy-toolkit: Windows Schannel wants a reachable revocation point for the
session certificate, so certificates point at a tiny loopback HTTP CRL server.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .constants import API_HOST

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
except ImportError:  # pragma: no cover - friendly error when dependency missing
    x509 = None

CRL_PORTS = (8080, 18080, 28080, 38080, 48080)
CAPTURE_CERT_DAYS = 2


class CertificateError(RuntimeError):
    pass


def _require_cryptography() -> None:
    if x509 is None:
        raise CertificateError("built-in capture requires the 'cryptography' package (>=42)")


def _cdp_url(port: int) -> str:
    return f"http://127.0.0.1:{int(port)}/ca.crl"


def pick_crl_port(preferred: int | None = None) -> int:
    """Pick an explicit loopback port that can be bound now."""
    candidates = (int(preferred),) if preferred is not None else CRL_PORTS
    last_error: OSError | None = None
    for port in candidates:
        if not (1 <= port <= 65535):
            raise CertificateError(f"invalid CRL port: {port}")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            return port
        except OSError as exc:
            last_error = exc
        finally:
            sock.close()
    raise CertificateError(
        "no local CRL port is available (tried "
        + ", ".join(str(p) for p in candidates)
        + f"): {last_error}"
    )


def _write_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _add_revocation_extensions(builder, *, is_ca: bool, crl_port: int):
    builder = builder.add_extension(
        x509.CRLDistributionPoints([
            x509.DistributionPoint(
                full_name=[x509.UniformResourceIdentifier(_cdp_url(crl_port))],
                relative_name=None, reasons=None, crl_issuer=None,
            )
        ]),
        critical=False,
    )
    if not is_ca:
        builder = builder.add_extension(
            x509.AuthorityInformationAccess([
                x509.AccessDescription(
                    x509.oid.AuthorityInformationAccessOID.CA_ISSUERS,
                    x509.UniformResourceIdentifier(_cdp_url(crl_port)),
                )
            ]),
            critical=False,
        )
    return builder


def generate_capture_certs(
    out_dir: str | Path, *, host: str = API_HOST, crl_port: int, days: int = CAPTURE_CERT_DAYS
) -> dict:
    """Generate CA + leaf + empty CRL in out_dir; never persist the CA private key."""
    _require_cryptography()
    if days > 7 or days < 1:
        raise CertificateError("certificate lifetime must be 1..7 days")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(out, 0o700)
    except OSError:
        pass
    for name in ("server.key", "server.pem", "anchor.pem", "anchor.cer", "ca.crl", "session.json"):
        stale = out / name
        if stale.exists():
            stale.unlink()

    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "HD2 BlueCoin Case Local Capture CA")])
    ca_builder = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.NameConstraints(permitted_subtrees=[x509.DNSName(host)], excluded_subtrees=None),
            critical=True,
        )
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
    )
    ca_builder = _add_revocation_extensions(ca_builder, is_ca=True, crl_port=crl_port)
    ca_cert = ca_builder.sign(ca_key, hashes.SHA256())

    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
        .issuer_name(ca_cert.subject)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=True,
            data_encipherment=False, key_agreement=False, key_cert_sign=False,
            crl_sign=False, encipher_only=False, decipher_only=False,
        ), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
    )
    leaf_builder = _add_revocation_extensions(leaf_builder, is_ca=False, crl_port=crl_port)
    leaf_cert = leaf_builder.sign(ca_key, hashes.SHA256())

    crl = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ca_cert.subject)
        .last_update(now - timedelta(minutes=5))
        .next_update(now + timedelta(days=days + 1))
        .add_extension(x509.CRLNumber(1), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    _write_key(out / "server.key", leaf_key)
    (out / "server.pem").write_bytes(leaf_cert.public_bytes(serialization.Encoding.PEM))
    (out / "server.chain.pem").write_bytes(
        leaf_cert.public_bytes(serialization.Encoding.PEM)
        + ca_cert.public_bytes(serialization.Encoding.PEM)
    )
    anchor_pem = ca_cert.public_bytes(serialization.Encoding.PEM)
    anchor_der = ca_cert.public_bytes(serialization.Encoding.DER)
    (out / "anchor.pem").write_bytes(anchor_pem)
    (out / "anchor.cer").write_bytes(anchor_der)
    (out / "ca.crl").write_bytes(crl.public_bytes(serialization.Encoding.DER))
    # The CA private key is intentionally not serialized; dropping the last
    # reference lets the process release it after leaf/CRL signing.
    meta = {
        "format": "hd2bluecoin-capture-cert-v1",
        "host": host,
        "crl_port": int(crl_port),
        "ca_thumbprint_sha1": ca_cert.fingerprint(hashes.SHA1()).hex().upper(),
        "ca_sha256": hashlib.sha256(anchor_der).hexdigest(),
        "leaf_sha256": hashlib.sha256(leaf_cert.public_bytes(serialization.Encoding.DER)).hexdigest(),
        "not_before": ca_cert.not_valid_before_utc.isoformat(),
        "not_after": ca_cert.not_valid_after_utc.isoformat(),
        "days": days,
        "server_pem": str(out / "server.pem"),
        "server_key": str(out / "server.key"),
        "anchor_pem": str(out / "anchor.pem"),
        "anchor_cer": str(out / "anchor.cer"),
        "crl_der": str(out / "ca.crl"),
    }
    (out / "session.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    del ca_key
    return meta


def validate_loopback_ipv4(value: str) -> str:
    try:
        addr = ipaddress.ip_address(value)
    except ValueError as exc:
        raise CertificateError("listen IP must be an IPv4 address") from exc
    if not isinstance(addr, ipaddress.IPv4Address) or addr.is_loopback or addr.is_unspecified:
        raise CertificateError("listen IP must be a non-loopback IPv4 address")
    return str(addr)
