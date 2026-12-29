from __future__ import annotations

import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hd2bluecoin import keyblock


SYNTHETIC_PLAIN = bytes(((i * 13 + 7) ^ 0xA5) & 0xFF for i in range(512))


def build_pe_with_legacy_table(plain: bytes) -> bytes:
    """Small synthetic PE32+ mapping LEGACY_TABLE_RVA into a tiny .rdata."""
    section_va = 0x16FB000
    section_raw_off = 0x1000
    section_size = 0x2000
    delta = keyblock.LEGACY_TABLE_RVA - section_va
    assert 0 <= delta <= section_size - 512
    data = bytearray(section_raw_off + section_size)
    data[0:2] = b"MZ"
    pe_off = 0x80
    struct.pack_into("<I", data, 0x3C, pe_off)
    data[pe_off : pe_off + 4] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, pe_off + 4, 0x8664, 1, 0, 0, 0, 0xF0, 0x22)
    opt_off = pe_off + 24
    struct.pack_into("<H", data, opt_off, 0x20B)
    sec_off = opt_off + 0xF0
    data[sec_off : sec_off + 8] = b".rdata\0\0"
    struct.pack_into("<IIII", data, sec_off + 8, section_size, section_va, section_size, section_raw_off)
    raw = keyblock.xor_decode(plain, keyblock.LEGACY_XOR_KEY)
    data[section_raw_off + delta : section_raw_off + delta + 512] = raw
    return bytes(data)


class KeyblockTests(unittest.TestCase):
    def test_parse_sections_and_rva_mapping(self) -> None:
        data = build_pe_with_legacy_table(SYNTHETIC_PLAIN)
        secs = keyblock.parse_sections(data)
        self.assertEqual([s["name"] for s in secs], [".rdata"])
        off = keyblock.rva_to_offset(secs, keyblock.LEGACY_TABLE_RVA)
        self.assertEqual(off, 0x1000 + (keyblock.LEGACY_TABLE_RVA - 0x16FB000))
        self.assertIsNone(keyblock.rva_to_offset(secs, 0x90000000))
        self.assertEqual(keyblock.xor_decode(keyblock.xor_decode(SYNTHETIC_PLAIN, 0x1234), 0x1234), SYNTHETIC_PLAIN)

    def test_extract_legacy_block_from_synthetic_pe(self) -> None:
        data = build_pe_with_legacy_table(SYNTHETIC_PLAIN)
        self.assertEqual(keyblock.extract_table_block(data), SYNTHETIC_PLAIN)
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "synthetic.exe"
            fp.write_bytes(data)
            self.assertEqual(keyblock.extract_legacy_keyblock(fp), SYNTHETIC_PLAIN)

    def test_invalid_pe_and_unmapped_rva(self) -> None:
        with self.assertRaises(keyblock.KeyblockError):
            keyblock.parse_sections(b"not a PE")
        data = bytearray(build_pe_with_legacy_table(SYNTHETIC_PLAIN))
        struct.pack_into("<H", data, 0x98, 0x10B)  # PE32 instead of PE32+
        with self.assertRaises(keyblock.KeyblockError):
            keyblock.parse_sections(bytes(data))
        good = build_pe_with_legacy_table(SYNTHETIC_PLAIN)
        with self.assertRaises(keyblock.KeyblockError):
            keyblock.extract_table_block(good, rva=0x999999, xor_key=keyblock.LEGACY_XOR_KEY)
        with self.assertRaises(keyblock.KeyblockError):
            keyblock.xor_decode(b"1234567", keyblock.LEGACY_XOR_KEY)

    def test_load_keyblock_file_checks_exact_size(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "block.bin"
            good.write_bytes(SYNTHETIC_PLAIN)
            self.assertEqual(keyblock.load_keyblock_file(good), SYNTHETIC_PLAIN)
            bad = Path(td) / "short.bin"
            bad.write_bytes(b"short")
            with self.assertRaises(keyblock.KeyblockError):
                keyblock.load_keyblock_file(bad)

    def test_steam_vdf_library_parser(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vdf = Path(td) / "libraryfolders.vdf"
            vdf.write_text(
                '"libraryfolders"\n{\n"0"\n{\n"path"\t\t"E:\\\\Steam"\n}\n'
                '"1"\n{\n"path"\t\t"D:\\\\SteamLibrary"\n}\n}\n',
                encoding="utf-8",
            )
            libs = keyblock._steam_libraries_from_vdf(vdf)
            self.assertEqual([str(p) for p in libs], [r"E:\Steam", r"D:\SteamLibrary"])
            self.assertEqual(keyblock._steam_libraries_from_vdf(Path(td) / "missing.vdf"), [])

    def test_hd2_exe_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fake-helldivers2.exe"
            fp.write_bytes(b"MZ")
            with mock.patch.dict(os.environ, {"HD2_EXE": str(fp)}):
                self.assertEqual(keyblock.find_game_exe(), fp)


if __name__ == "__main__":
    unittest.main()
