"""Launch the privileged helper: directly if already elevated, otherwise via UAC."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path


class ElevationError(RuntimeError):
    pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run_direct(args: list[str], cwd: str) -> int:
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    proc = subprocess.run(args, cwd=cwd, creationflags=flags, check=False)
    return int(proc.returncode)


def _run_shell_execute_ex(args: list[str], cwd: str) -> int:
    if os.name != "nt":
        raise ElevationError("the capture privilege helper is Windows-only")

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", ctypes.c_void_p),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", ctypes.c_void_p),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", ctypes.c_void_p),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", ctypes.c_void_p),
            ("hProcess", ctypes.c_void_p),
        ]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = wintypes.BOOL

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040 | 0x00000100  # NOCLOSEPROCESS | NOASYNC
    info.lpVerb = "runas"
    info.lpFile = sys.executable
    info.lpParameters = subprocess.list2cmdline(args)
    info.lpDirectory = cwd
    info.nShow = 0  # SW_HIDE
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:  # ERROR_CANCELLED
            raise ElevationError("UAC elevation was cancelled; no hosts/certificate change was made")
        raise ElevationError(f"could not start elevated helper (Windows error {error})")
    handle = info.hProcess
    if not handle:
        raise ElevationError("elevated helper started without a process handle")
    try:
        wait = kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        if wait != 0:
            raise ElevationError(f"waiting for elevated helper failed (code {wait})")
        code = wintypes.DWORD(0)
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise ElevationError("could not read elevated helper exit code")
        return int(code.value)
    finally:
        kernel32.CloseHandle(handle)


def run_privileged_helper(action: str, *, state_file: Path, result_file: Path) -> dict:
    """Run hd2bluecoin._privileged with admin rights and return its JSON report."""
    if action not in ("arm", "disarm"):
        raise ElevationError(f"unsupported privileged action: {action}")
    try:
        result_file.unlink()
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise ElevationError(f"cannot clear helper result file: {exc}") from exc
    cwd = str(Path(__file__).resolve().parent.parent)
    helper_args = [
        "-m", "hd2bluecoin._privileged", action,
        "--state-file", str(state_file),
        "--result-file", str(result_file),
    ]
    if is_admin():
        code = _run_direct([sys.executable, *helper_args], cwd)
    else:
        # _run_shell_execute_ex sets lpFile=sys.executable itself; pass only
        # the module arguments here or Python would try to open python.exe as
        # a script and exit 1 before writing a result.
        code = _run_shell_execute_ex(helper_args, cwd)
    if not result_file.exists():
        raise ElevationError(f"privileged helper produced no result (exit {code})")
    try:
        result = json.loads(result_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ElevationError(f"privileged helper result is unreadable: {exc}") from exc
    if not isinstance(result, dict):
        raise ElevationError("privileged helper returned a non-object result")
    result["_helper_exit_code"] = code
    return result
