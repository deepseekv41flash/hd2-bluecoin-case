"""PyInstaller entry point for the windowed GUI executable.

The same exe is re-entered with a private first argument for the elevated
helper.  Stream setup happens before any import that might write to stdio:
windowed PyInstaller builds have no console (sys.stdout/sys.stderr are None).
"""

from __future__ import annotations

import os
import sys


def _ensure_streams() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _ensure_streams()
    from hd2bluecoin._privileged import maybe_run_helper

    helper_code = maybe_run_helper(argv)
    if helper_code is not None:
        return helper_code
    from hd2bluecoin.gui import main as gui_main

    return gui_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
