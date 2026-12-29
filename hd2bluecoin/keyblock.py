"""Locate the legacy signing block in the user's own game executable.

Only layout metadata is stored here. The decoded 512-byte block is produced
at runtime from the local executable and is never written to this repository.
"""

from __future__ import annotations

import os
import re
import struct
from pathlib import Path

BLOCK_SIZE = 512

# Build-47662 layout of the block historically paired with Key_ID t8w6.
# These are PE RVA/XOR metadata, not the block bytes.
LEGACY_TABLE_RVA = 0x16FCA30
LEGACY_XOR_KEY = 0x600FCF93417F6597


class KeyblockError(ValueError):
    pass


def parse_sections(data: bytes) -> list[dict]:
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise KeyblockError("not a PE file (missing MZ header)")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off : pe_off + 4] != b"PE\0\0":
        raise KeyblockError("not a PE file (missing PE signature)")
    _machine, nsec = struct.unpack_from("<HH", data, pe_off + 4)
    opt_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    if opt_off + opt_size > len(data):
        raise KeyblockError("truncated optional header")
    if struct.unpack_from("<H", data, opt_off)[0] != 0x20B:
        raise KeyblockError("expected a PE32+ (x64) executable")
    sec_off = opt_off + opt_size
    sections: list[dict] = []
    for i in range(nsec):
        off = sec_off + i * 40
        if off + 40 > len(data):
            raise KeyblockError("truncated section table")
        raw_name = data[off : off + 8].split(b"\0", 1)[0]
        name = raw_name.decode("ascii", "replace")
        vsize, va, raw_size, raw_off = struct.unpack_from("<IIII", data, off + 8)
        sections.append({
            "name": name, "virtual_size": vsize, "virtual_address": va,
            "raw_size": raw_size, "raw_offset": raw_off,
        })
    return sections


def rva_to_offset(sections: list[dict], rva: int) -> int | None:
    for sec in sections:
        va = sec["virtual_address"]
        span = max(sec["virtual_size"], sec["raw_size"])
        if va <= rva < va + span:
            delta = rva - va
            return sec["raw_offset"] + delta if delta < sec["raw_size"] else None
    return None


def xor_decode(raw: bytes, key: int) -> bytes:
    if len(raw) % 8:
        raise KeyblockError("XOR table length must be a multiple of 8")
    return b"".join(
        struct.pack("<Q", struct.unpack_from("<Q", raw, i)[0] ^ key)
        for i in range(0, len(raw), 8)
    )


def extract_table_block(data: bytes, *, rva: int = LEGACY_TABLE_RVA, xor_key: int = LEGACY_XOR_KEY) -> bytes:
    """Decode one 512-byte block from a PE image at the given table RVA."""
    sections = parse_sections(data)
    off = rva_to_offset(sections, rva)
    if off is None or off + BLOCK_SIZE > len(data):
        raise KeyblockError(
            "legacy signing table RVA is not mapped in this executable; "
            "pass --keyblock-file from the research lab's verified extraction"
        )
    return xor_decode(data[off : off + BLOCK_SIZE], xor_key)


def extract_legacy_keyblock(exe_path: str | Path) -> bytes:
    """Read and decode the legacy local block from the original on-disk exe."""
    return extract_table_block(Path(exe_path).read_bytes())


def load_keyblock_file(path: str | Path) -> bytes:
    data = Path(path).read_bytes()
    if len(data) != BLOCK_SIZE:
        raise KeyblockError(f"keyblock file must be {BLOCK_SIZE} bytes, got {len(data)}")
    return data


def _steam_libraries_from_vdf(path: Path) -> list[Path]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out: list[Path] = []
    for raw in re.findall(r'"path"\s+"((?:[^"\\]|\\.)+)"', text):
        decoded = raw.replace("\\\\", "\\")
        if decoded and decoded not in [str(p) for p in out]:
            out.append(Path(decoded))
    return out


def _registry_steam_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        import winreg
    except ImportError:
        return roots
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for key_name in (r"Software\Valve\Steam", r"Software\WOW6432Node\Valve\Steam"):
            try:
                with winreg.OpenKey(hive, key_name) as key:
                    for value_name in ("SteamPath", "InstallPath"):
                        try:
                            value, _kind = winreg.QueryValueEx(key, value_name)
                        except OSError:
                            continue
                        candidate = Path(str(value).replace("/", "\\"))
                        if all(str(candidate).lower() != str(p).lower() for p in roots):
                            roots.append(candidate)
            except OSError:
                continue
    return roots


def find_game_exe() -> Path | None:
    """Best-effort local Steam discovery; never downloads or launches anything."""
    env_path = os.environ.get("HD2_EXE")
    if env_path and Path(env_path).is_file():
        return Path(env_path)
    roots: list[Path] = []
    for program_files in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if program_files:
            roots.append(Path(program_files) / "Steam")
    roots.extend(_registry_steam_roots())
    libraries: list[Path] = []
    for root in roots:
        for lib in [root, *_steam_libraries_from_vdf(root / "steamapps" / "libraryfolders.vdf")]:
            if all(str(lib).lower() != str(existing).lower() for existing in libraries):
                libraries.append(lib)
    for library in libraries:
        exe = library / "steamapps" / "common" / "Helldivers 2" / "bin" / "helldivers2.exe"
        if exe.is_file():
            return exe
    return None
