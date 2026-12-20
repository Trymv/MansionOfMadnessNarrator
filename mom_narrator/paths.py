"""Locations of files that ship with the app."""
from __future__ import annotations

import sys
from pathlib import Path


def _find_project_root() -> Path:
    # When bundled with PyInstaller, data files are unpacked next to the executable's temp folder.
    bundle_directory = getattr(sys, "_MEIPASS", None)
    if bundle_directory:
        return Path(bundle_directory)
    return Path(__file__).resolve().parent.parent


PROJECT_ROOT = _find_project_root()
ICON_DIRECTORY = PROJECT_ROOT / "assets" / "icons"
