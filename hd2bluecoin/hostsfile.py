"""Pure hosts-file helpers used by the capture parent and elevated helper."""

from __future__ import annotations

import os
from pathlib import Path

from .constants import API_HOST, HOSTS_MARKER


def system_hosts_path() -> Path:
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    return Path(root) / "System32" / "drivers" / "etc" / "hosts"


def decode_hosts(data: bytes) -> str:
    # latin-1 is a lossless byte<->codepoint map for arbitrary hosts encodings.
    return data.decode("latin-1")


def encode_hosts(text: str) -> bytes:
    return text.encode("latin-1")


def _line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _mapping_parts(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return []
    return stripped.split("#", 1)[0].split()


def active_api_mappings(text: str, host: str = API_HOST) -> list[str]:
    """Return active (non-comment) hosts lines mapping the API host."""
    out: list[str] = []
    for line in text.splitlines():
        parts = _mapping_parts(line)
        if len(parts) >= 2 and any(token.lower() == host.lower() for token in parts[1:]):
            out.append(line)
    return out


def has_our_mapping(text: str, host: str = API_HOST, marker: str = HOSTS_MARKER) -> bool:
    return any(marker in line for line in active_api_mappings(text, host))


def add_mapping(text: str, line: str, host: str = API_HOST) -> str:
    """Append one managed hosts line, preserving every existing byte."""
    if not line.endswith(marker_end := f" {HOSTS_MARKER}"):
        raise ValueError(f"managed hosts line must end with {marker_end!r}")
    existing = active_api_mappings(text, host)
    if existing:
        raise ValueError("an active hosts mapping for the API host already exists: " + existing[0].strip())
    newline = _line_ending(text)
    prefix = text
    if prefix and not prefix.endswith(("\n", "\r")):
        prefix += newline
    return prefix + line + newline


def remove_marker_lines(text: str, marker: str = HOSTS_MARKER) -> tuple[str, int]:
    """Remove only lines containing our unique marker; return (new_text, removed)."""
    kept: list[str] = []
    removed = 0
    for line in text.splitlines(keepends=True):
        if marker in line:
            removed += 1
        else:
            kept.append(line)
    return "".join(kept), removed
