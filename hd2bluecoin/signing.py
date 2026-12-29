"""Offline request-signing primitives for the ActivityV2 product case.

Adapted from the author's MIT-licensed research repository
https://github.com/deepseekv41flash/hd2-signature-lab at commit
e873942c59e4eaee8d1df7e7cf76004b8ba3a046, and relicensed here by the
copyright holder as part of this GPL-3.0-only application repository.

No network, token, production keyblock or captured request lives here.
"""

from __future__ import annotations

import base64
import hashlib
import struct
import time

MASK64 = (1 << 64) - 1
HASH_MULTIPLIER = 0xC6A4A7935BD1E995
CLOCK_MULTIPLIER = 0x023CA98CE50E9B5D
KEYBLOCK_SIZE = 512


class SigningError(ValueError):
    """Invalid input for signature calculation."""


def _u64(x: int) -> int:
    return x & MASK64


def custom_hash(data: bytes, seed: int) -> int:
    """64-bit word hash used by the UA-derived request-key schedule."""
    h = _u64(seed)
    full = len(data) >> 3
    for i in range(full):
        word = struct.unpack_from("<Q", data, i * 8)[0]
        word = _u64(word * HASH_MULTIPLIER)
        mixed = _u64(((word >> 47) ^ word) * HASH_MULTIPLIER)
        h = _u64((h ^ mixed) * HASH_MULTIPLIER)
    tail = data[full * 8 :]
    if tail:
        value = 0
        for j, byte in enumerate(tail):
            value ^= byte << (8 * j)
        h = _u64((value ^ h) * HASH_MULTIPLIER)
    return h


def derive_k8(user_agent: bytes | str, ct: int) -> int:
    """Derive the per-request 64-bit k8 from User-Agent bytes and ct."""
    if isinstance(user_agent, str):
        user_agent = user_agent.encode("latin-1")
    if not isinstance(user_agent, (bytes, bytearray)):
        raise TypeError("user_agent must be bytes or str")
    ua = bytes(user_agent)
    if not ua:
        raise SigningError("user_agent must not be empty")
    if not isinstance(ct, int) or isinstance(ct, bool) or not (0 < ct < 1 << 64):
        raise SigningError("ct must be a positive unsigned 64-bit integer")
    h0 = custom_hash(ua, _u64(len(ua) * HASH_MULTIPLIER))
    t1 = _u64(((h0 >> 47) ^ h0) * HASH_MULTIPLIER)
    t2 = _u64(((t1 >> 47) ^ t1) * HASH_MULTIPLIER)
    t3 = _u64(((t2 >> 47) ^ t2) * HASH_MULTIPLIER)
    t4 = ((CLOCK_MULTIPLIER * (ct >> 7)) >> 64) >> 11
    return _u64((t3 ^ t4) * HASH_MULTIPLIER)


def xor_body(body: bytes, k8: int) -> bytes:
    """XOR the wire body with little-endian k8 bytes repeated cyclically."""
    key_bytes = struct.pack("<Q", k8)
    return bytes(byte ^ key_bytes[i & 7] for i, byte in enumerate(body))


def compute_signature(
    *,
    body: bytes,
    ct: int,
    user_agent: bytes | str,
    key_id: bytes | str,
    keyblock: bytes,
) -> str:
    """Return the 44-character base64 X-Signature value for one request."""
    if not isinstance(body, (bytes, bytearray)):
        raise TypeError("body must be bytes")
    body = bytes(body)
    if not isinstance(keyblock, (bytes, bytearray)):
        raise TypeError("keyblock must be bytes")
    keyblock = bytes(keyblock)
    if len(keyblock) != KEYBLOCK_SIZE:
        raise SigningError(f"keyblock must be exactly {KEYBLOCK_SIZE} bytes")
    if isinstance(key_id, str):
        try:
            key_id_b = key_id.encode("ascii")
        except UnicodeEncodeError as exc:
            raise SigningError("key_id must be ASCII") from exc
    elif isinstance(key_id, (bytes, bytearray)):
        key_id_b = bytes(key_id)
    else:
        raise TypeError("key_id must be bytes or str")
    if not key_id_b or b"\r" in key_id_b or b"\n" in key_id_b:
        raise SigningError("key_id must be non-empty ASCII without newlines")
    if isinstance(user_agent, str):
        try:
            ua = user_agent.encode("latin-1")
        except UnicodeEncodeError as exc:
            raise SigningError("user_agent must be latin-1 text") from exc
    elif isinstance(user_agent, (bytes, bytearray)):
        ua = bytes(user_agent)
    else:
        raise TypeError("user_agent must be bytes or str")
    k8 = derive_k8(ua, ct)
    material = key_id_b + struct.pack("<Q", k8) + xor_body(body, k8) + keyblock
    return base64.b64encode(hashlib.sha256(material).digest()).decode("ascii")


def ct_now() -> int:
    """Current Unix time in microseconds, the clock domain used by ct."""
    return time.time_ns() // 1_000
