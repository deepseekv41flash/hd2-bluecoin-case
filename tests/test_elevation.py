from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hd2bluecoin import elevation, runtime


class ElevationArgumentTests(unittest.TestCase):
    def test_non_admin_shell_execute_receives_module_args_without_duplicate_python(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-elev-") as td:
            result = Path(td) / "result.json"

            def fake_execute(args, cwd):
                self.assertEqual(args[:3], ["-m", "hd2bluecoin._privileged", "disarm"])
                self.assertNotIn(sys.executable, args)
                self.assertIn("--state-file", args)
                self.assertEqual(args[-1], str(result))
                result.write_text(json.dumps({"ok": True, "hosts_clean": True}), encoding="utf-8")
                return 0

            with mock.patch.object(elevation, "is_admin", return_value=False), \
                 mock.patch.object(elevation, "_run_shell_execute_ex", side_effect=fake_execute) as shell:
                out = elevation.run_privileged_helper(
                    "disarm", state_file=Path(td) / "state.json", result_file=result
                )
            shell.assert_called_once()
            self.assertTrue(out["ok"])
            self.assertEqual(out["_helper_exit_code"], 0)

    def test_admin_direct_path_prepends_python_executable(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-elev-") as td:
            result = Path(td) / "result.json"

            def fake_direct(args, cwd):
                self.assertEqual(args[0], sys.executable)
                self.assertEqual(args[1:4], ["-m", "hd2bluecoin._privileged", "arm"])
                result.write_text(json.dumps({"ok": False, "error": "synthetic"}), encoding="utf-8")
                return 1

            with mock.patch.object(elevation, "is_admin", return_value=True), \
                 mock.patch.object(elevation, "_run_direct", side_effect=fake_direct) as direct:
                out = elevation.run_privileged_helper(
                    "arm", state_file=Path(td) / "state.json", result_file=result
                )
            direct.assert_called_once()
            self.assertFalse(out["ok"])
            self.assertEqual(out["_helper_exit_code"], 1)

    def test_missing_result_and_unsupported_action_are_errors(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-elev-") as td:
            result = Path(td) / "missing-result.json"
            with mock.patch.object(elevation, "is_admin", return_value=False), \
                 mock.patch.object(elevation, "_run_shell_execute_ex", return_value=1):
                with self.assertRaises(elevation.ElevationError):
                    elevation.run_privileged_helper(
                        "disarm", state_file=Path(td) / "state.json", result_file=result
                    )
            with self.assertRaises(elevation.ElevationError):
                elevation.run_privileged_helper(
                    "delete-everything", state_file=Path(td) / "state.json", result_file=result
                )

    def test_frozen_non_admin_reenters_same_exe_with_private_flag(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-elev-frozen-") as td:
            app = Path(td) / "app"
            app.mkdir()
            exe = app / "HD2 Blue Coin Case.exe"
            exe.write_bytes(b"")
            state = app / "state.json"
            result = app / "result.json"

            def fake_execute(args, cwd):
                self.assertEqual(args[0], runtime.HELPER_FLAG)
                self.assertEqual(args[1], "arm")
                self.assertEqual(args[2:6], ["--state-file", str(state), "--result-file", str(result)])
                self.assertNotIn(sys.executable, args)
                self.assertEqual(cwd, str(app))
                result.write_text(json.dumps({"ok": True}), encoding="utf-8")
                return 0

            with mock.patch.object(elevation.runtime, "is_frozen", return_value=True), \
                 mock.patch.object(elevation.runtime, "install_dir", return_value=app), \
                 mock.patch.object(elevation.sys, "executable", str(exe)), \
                 mock.patch.object(elevation, "is_admin", return_value=False), \
                 mock.patch.object(elevation, "_run_shell_execute_ex", side_effect=fake_execute) as shell:
                out = elevation.run_privileged_helper("arm", state_file=state, result_file=result)
            shell.assert_called_once()
            self.assertTrue(out["ok"])

    def test_frozen_admin_direct_path_uses_same_exe_and_private_flag(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hd2bc-elev-frozen-admin-") as td:
            app = Path(td) / "app"
            app.mkdir()
            exe = app / "hd2-bluecoin.exe"
            exe.write_bytes(b"")
            state = app / "state.json"
            result = app / "result.json"

            def fake_direct(args, cwd):
                self.assertEqual(args[0], str(exe))
                self.assertEqual(args[1], runtime.HELPER_FLAG)
                self.assertEqual(args[2], "disarm")
                self.assertEqual(cwd, str(app))
                result.write_text(json.dumps({"ok": False, "error": "synthetic"}), encoding="utf-8")
                return 1

            with mock.patch.object(elevation.runtime, "is_frozen", return_value=True), \
                 mock.patch.object(elevation.runtime, "install_dir", return_value=app), \
                 mock.patch.object(elevation.sys, "executable", str(exe)), \
                 mock.patch.object(elevation, "is_admin", return_value=True), \
                 mock.patch.object(elevation, "_run_direct", side_effect=fake_direct) as direct:
                out = elevation.run_privileged_helper("disarm", state_file=state, result_file=result)
            direct.assert_called_once()
            self.assertFalse(out["ok"])
            self.assertEqual(out["_helper_exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
