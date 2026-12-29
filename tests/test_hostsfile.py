from __future__ import annotations

import unittest

from hd2bluecoin import hostsfile
from hd2bluecoin.constants import API_HOST, HOSTS_MARKER


class HostsFileTests(unittest.TestCase):
    def test_decode_encode_lossless(self) -> None:
        raw = b"\xef\xbb\xbf# comment\r\n127.0.0.1 localhost\r\n10.0.0.1 host \x80\xff"
        self.assertEqual(hostsfile.encode_hosts(hostsfile.decode_hosts(raw)), raw)

    def test_active_mapping_detection_ignores_comments_and_aliases(self) -> None:
        text = (
            "# 100.67.166.116 api.live.prod.thehelldiversgame.com # hd2-bluecoin-case\r\n"
            "127.0.0.1 localhost\r\n"
            "100.67.166.116 api.live.prod.thehelldiversgame.com # other tool\r\n"
        )
        active = hostsfile.active_api_mappings(text)
        self.assertEqual(len(active), 1)
        self.assertIn("other tool", active[0])
        self.assertFalse(hostsfile.has_our_mapping(text))
        own = "10.1.2.3 " + API_HOST + " " + HOSTS_MARKER + "\r\n"
        self.assertTrue(hostsfile.has_our_mapping(own))

    def test_add_mapping_preserves_existing_bytes_and_uses_line_ending(self) -> None:
        original = b"# header\r\n127.0.0.1 localhost\r\n10.0.0.1 custom"
        text = hostsfile.decode_hosts(original)
        line = "100.67.166.116 " + API_HOST + " " + HOSTS_MARKER
        updated = hostsfile.encode_hosts(hostsfile.add_mapping(text, line))
        self.assertTrue(updated.startswith(original))
        self.assertEqual(
            updated,
            original + b"\r\n100.67.166.116 api.live.prod.thehelldiversgame.com # hd2-bluecoin-case\r\n",
        )
        self.assertEqual(len(hostsfile.active_api_mappings(hostsfile.decode_hosts(updated))), 1)

    def test_add_mapping_refuses_existing_active_mapping(self) -> None:
        text = "100.67.166.116 " + API_HOST + " # hd2proxy\r\n"
        with self.assertRaises(ValueError):
            hostsfile.add_mapping(text, "10.1.2.3 " + API_HOST + " " + HOSTS_MARKER)

    def test_remove_marker_only_removes_our_lines(self) -> None:
        original = (
            "# keep\r\n"
            "127.0.0.1 localhost\r\n"
            "100.67.166.116 api.live.prod.thehelldiversgame.com # hd2proxy\r\n"
            "# 10.0.0.1 api.live.prod.thehelldiversgame.com # hd2-bluecoin-case\r\n"
            "10.0.0.2 api.live.prod.thehelldiversgame.com # hd2-bluecoin-case\r\n"
            "10.0.0.3 other.example # other\r\n"
        )
        updated, removed = hostsfile.remove_marker_lines(original)
        self.assertEqual(removed, 2)
        self.assertNotIn(HOSTS_MARKER, updated)
        self.assertIn("# hd2proxy", updated)
        self.assertIn("10.0.0.3 other.example # other", updated)
        self.assertEqual(updated, "# keep\r\n127.0.0.1 localhost\r\n100.67.166.116 api.live.prod.thehelldiversgame.com # hd2proxy\r\n10.0.0.3 other.example # other\r\n")
        again, n = hostsfile.remove_marker_lines(updated)
        self.assertEqual(n, 0)
        self.assertEqual(again, updated)


if __name__ == "__main__":
    unittest.main()
