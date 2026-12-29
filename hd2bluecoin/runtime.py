"""Runtime location helpers shared by source runs and PyInstaller-frozen runs.

The source checkout and a frozen (onedir) application have different read-only
resource roots and stable application directories.  Everything that decides
where to *write* state or where the helper executable lives must go through
this module rather than deriving a repository root from ``__file__``.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Private switch used to run the elevated helper with the very same executable.
# It is only a dispatch flag; all state validation still happens in _privileged.
HELPER_FLAG = "--internal-privileged-helper"


def is_frozen() -> bool:
    """True when running from a PyInstaller (or similar) frozen executable."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Directory holding bundled read-only resources.

    For a PyInstaller onedir build this is the ``_internal`` directory
    (``sys._MEIPASS``).  In a source checkout it is the repository root.
    """
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def install_dir() -> Path:
    """Stable application directory (exe folder when frozen, repo root in source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return resource_root()


def protected_roots() -> tuple[Path, ...]:
    """Directories that must never receive captured tokens or private state."""
    roots: list[Path] = []
    for candidate in (install_dir(), resource_root()):
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate.absolute()
        if resolved not in roots:
            roots.append(resolved)
    return tuple(roots)


def is_protected_path(path: str | Path) -> bool:
    """True if *path* is inside the checkout / install tree or bundled resources."""
    target = Path(path).expanduser()
    try:
        target = target.resolve()
    except OSError:
        target = target.absolute()
    for root in protected_roots():
        try:
            target.relative_to(root)
            return True
        except ValueError:
            continue
    return False
