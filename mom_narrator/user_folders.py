"""Where each operating system keeps an app's settings and data for the current user."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_FOLDER_NAME = "mom-narrator"


def _mac_app_folder() -> Path:
    return Path.home() / "Library" / "Application Support" / APP_FOLDER_NAME


def get_settings_folder() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", str(Path.home()))) / APP_FOLDER_NAME
    if sys.platform == "darwin":
        return _mac_app_folder()
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / APP_FOLDER_NAME


def get_data_folder() -> Path:
    """Holds the installed app, and next to it the voices and saves, which updating the app keeps."""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_FOLDER_NAME
    if sys.platform == "darwin":
        return _mac_app_folder()
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / APP_FOLDER_NAME
