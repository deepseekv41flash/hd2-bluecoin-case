"""Per-user private state locations (never inside the repository)."""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "HD2BlueCoinCase"


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DIR_NAME


def capture_home() -> Path:
    override = os.environ.get("HD2_BLUECOIN_CAPTURE_DIR")
    return Path(override) if override else app_data_dir() / "capture"


def default_token_file() -> Path:
    return app_data_dir() / "session_token.txt"
