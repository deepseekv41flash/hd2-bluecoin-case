from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hd2bluecoin import cli, runtime


class RuntimePathTests(unittest.TestCase):
    def test_source_mode_uses_repo_root_and_protects_it(self) -> None:
        self.assertFalse(runtime.is_frozen())
        repo_root = Path(runtime.__file__).resolve().parent.parent
        self.assertEqual(runtime.install_dir(), repo_root)
        self.assertEqual(runtime.resource_root(), repo_root)
        self.assertTrue(runtime.is_protected_path(repo_root / "new_file.txt"))
        with tempfile.TemporaryDirectory(prefix="hd2bc-runtime-") as td:
            self.assertFalse(runtime.is_protected_path(Path(td) / "outside.txt"))

    def test_frozen_mode_uses_exe_folder_and_meipass_roots(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-runtime-frozen-") as td:
            root = Path(td)
            app = root / "app"
            internal = app / "_internal"
            internal.mkdir(parents=True)
            exe = app / "HD2 Blue Coin Case.exe"
            exe.write_bytes(b"")
            with mock.patch.object(runtime, "is_frozen", return_value=True), \
                 mock.patch.object(runtime.sys, "executable", str(exe)), \
                 mock.patch.object(runtime.sys, "_MEIPASS", str(internal), create=True):
                self.assertEqual(runtime.install_dir(), app.resolve())
                self.assertEqual(runtime.resource_root(), internal.resolve())
                self.assertTrue(runtime.is_protected_path(app / "captured.txt"))
                self.assertTrue(runtime.is_protected_path(internal / "captured.txt"))
                self.assertFalse(runtime.is_protected_path(root / "captured.txt"))


class HelperDispatchTests(unittest.TestCase):
    def test_cli_dispatches_private_helper_before_argparse(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-helper-") as td:
            root = Path(td)
            home = root / "capture"
            home.mkdir()
            outside_state = root / "state.json"
            outside_state.write_text("{}", encoding="utf-8")
            result_file = home / "privilege-result.json"
            with mock.patch.dict(os.environ, {"HD2_BLUECOIN_CAPTURE_DIR": str(home)}):
                rc = cli.main([
                    runtime.HELPER_FLAG, "arm",
                    "--state-file", str(outside_state),
                    "--result-file", str(result_file),
                ])
            self.assertEqual(rc, 1)
            payload = json.loads(result_file.read_text(encoding="utf-8"))
            self.assertFalse(payload["ok"])
            self.assertIn("outside the approved capture directory", payload["error"])


if __name__ == "__main__":
    unittest.main()
