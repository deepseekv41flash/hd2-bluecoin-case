"""Opt-in per-user encrypted session-token vault (Windows DPAPI).

The vault stores only a DPAPI-protected token blob plus display metadata. It is
bound to the current Windows user, not to the process or the game session, so
it survives a restart but is NOT revocation or protection against malware
running as the same logged-in user.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import tempfile
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

from .client import UUID_RE, token_sha8
from .paths import app_data_dir

VAULT_VERSION = 1
VAULT_PROTECTION = "windows-dpapi-current-user"
CRYPTPROTECT_UI_FORBIDDEN = 0x1
VAULT_ENV_OVERRIDE = "HD2_BLUECOIN_VAULT_FILE"
_SHA8_RE = re.compile(r"^[0-9a-f]{8}$")


class TokenStoreError(RuntimeError):
    """The encrypted token vault could not be safely read or written."""


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]


def default_vault_file() -> Path:
    override = os.environ.get(VAULT_ENV_OVERRIDE)
    return Path(override) if override else app_data_dir() / "session_vault.dat"


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    if os.name != "nt":
        raise TokenStoreError("Windows DPAPI vault is available on Windows only")
    buffer = ctypes.create_string_buffer(data, len(data))
    input_blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    output_blob = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    flags = CRYPTPROTECT_UI_FORBIDDEN
    if protect:
        function = crypt32.CryptProtectData
        function.argtypes = [
            ctypes.POINTER(_DataBlob), wintypes.LPCWSTR, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob),
        ]
        args = (ctypes.byref(input_blob), "HD2BlueCoinCase", None, None, None, flags, ctypes.byref(output_blob))
    else:
        function = crypt32.CryptUnprotectData
        function.argtypes = [
            ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob),
        ]
        args = (ctypes.byref(input_blob), None, None, None, None, flags, ctypes.byref(output_blob))
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not function(*args):
        raise TokenStoreError(f"Windows DPAPI operation failed (error {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def save_token(token: str, path: str | Path | None = None) -> Path:
    """Encrypt and atomically save a valid UUID session token for this Windows user."""
    if not isinstance(token, str) or not UUID_RE.fullmatch(token):
        raise TokenStoreError("refusing to save an invalid token")
    target = Path(path) if path is not None else default_vault_file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TokenStoreError("could not prepare the token vault directory") from exc
    encrypted = _dpapi(token.encode("ascii"), protect=True)
    document = {
        "version": VAULT_VERSION,
        "protection": VAULT_PROTECTION,
        "saved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "token_sha8": token_sha8(token),
        "token_encrypted": base64.b64encode(encrypted).decode("ascii"),
    }
    temp_name: str | None = None
    try:
        fd, temp_name = tempfile.mkstemp(prefix="." + target.name + ".", suffix=".tmp", dir=str(target.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_name, 0o600)
        except OSError:
            pass
        os.replace(temp_name, target)
        temp_name = None
    except OSError as exc:
        raise TokenStoreError("could not write the encrypted token vault") from exc
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
    return target


def _recognized_document(doc: object) -> bool:
    return (
        isinstance(doc, dict) and type(doc.get("version")) is int and doc.get("version") == VAULT_VERSION
        and doc.get("protection") == VAULT_PROTECTION
        and isinstance(doc.get("token_encrypted"), str) and bool(doc.get("token_encrypted"))
        and isinstance(doc.get("token_sha8"), str) and bool(_SHA8_RE.fullmatch(doc["token_sha8"]))
    )


def load_token(path: str | Path | None = None) -> str:
    """Decrypt and validate the saved UUID; errors never include token material."""
    target = Path(path) if path is not None else default_vault_file()
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TokenStoreError("no saved session token") from exc
    except (OSError, ValueError) as exc:
        raise TokenStoreError("saved session token is unreadable") from exc
    if not _recognized_document(doc):
        raise TokenStoreError("saved session token format is unsupported")
    assert isinstance(doc, dict)
    try:
        encrypted = base64.b64decode(doc["token_encrypted"], validate=True)
        raw = _dpapi(encrypted, protect=False)
        token = raw.decode("ascii")
    except Exception as exc:
        raise TokenStoreError("saved session token cannot be decrypted for this Windows user") from exc
    if not UUID_RE.fullmatch(token):
        raise TokenStoreError("saved session token is invalid")
    if token_sha8(token) != doc["token_sha8"]:
        raise TokenStoreError("saved session token failed its integrity check")
    return token


def vault_metadata(path: str | Path | None = None) -> dict:
    """Return non-secret display metadata without attempting decryption."""
    target = Path(path) if path is not None else default_vault_file()
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"exists": False}
    except Exception:
        return {"exists": True, "readable": False}
    if not isinstance(doc, dict):
        return {"exists": True, "readable": False}
    recognized = _recognized_document(doc)
    result = {"exists": True, "readable": recognized}
    if recognized:
        result["protection"] = VAULT_PROTECTION
        saved = doc.get("saved_utc")
        if isinstance(saved, str) and len(saved) <= 40:
            result["saved_utc"] = saved
        result["token_sha8"] = doc["token_sha8"]
    return result


def delete_token(path: str | Path | None = None) -> bool:
    """Delete the vault file; returns False when it was already absent."""
    target = Path(path) if path is not None else default_vault_file()
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise TokenStoreError("could not delete the saved session token") from exc

