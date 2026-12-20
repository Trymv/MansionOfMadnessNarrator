"""Finds the title and position of the window that has keyboard focus.

Windows uses the Win32 API. Linux (X11) uses the xdotool command when it is installed.
When the active window cannot be found, None is returned and the app assumes the game is active.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

LOGGER = logging.getLogger(__name__)

XDOTOOL_TIMEOUT_SECONDS = 2
DWM_EXTENDED_FRAME_BOUNDS = 9


@dataclass
class ActiveWindow:
    title: str
    left: Optional[int] = None
    top: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None

    @property
    def has_geometry(self) -> bool:
        return bool(self.width and self.height and self.width > 0 and self.height > 0)


def _get_windows_window_rectangle(window_handle):
    import ctypes
    from ctypes import wintypes

    rectangle = wintypes.RECT()
    # The extended frame bounds leave out the invisible resize border that GetWindowRect includes.
    result = ctypes.windll.dwmapi.DwmGetWindowAttribute(
        window_handle, DWM_EXTENDED_FRAME_BOUNDS, ctypes.byref(rectangle), ctypes.sizeof(rectangle),
    )
    if result != 0:
        ctypes.windll.user32.GetWindowRect(window_handle, ctypes.byref(rectangle))
    return rectangle


def _get_active_window_on_windows() -> Optional[ActiveWindow]:
    import ctypes

    user32 = ctypes.windll.user32
    window_handle = user32.GetForegroundWindow()
    if not window_handle:
        return None
    title_length = user32.GetWindowTextLengthW(window_handle)
    title_buffer = ctypes.create_unicode_buffer(title_length + 1)
    user32.GetWindowTextW(window_handle, title_buffer, title_length + 1)
    rectangle = _get_windows_window_rectangle(window_handle)
    return ActiveWindow(
        title=title_buffer.value,
        left=rectangle.left,
        top=rectangle.top,
        width=rectangle.right - rectangle.left,
        height=rectangle.bottom - rectangle.top,
    )


def _run_xdotool(*arguments: str) -> str:
    completed = subprocess.run(
        ["xdotool", "getactivewindow", *arguments], capture_output=True, text=True,
        timeout=XDOTOOL_TIMEOUT_SECONDS, check=True,
    )
    return completed.stdout.strip()


def _parse_xdotool_geometry(shell_output: str) -> dict:
    values = {}
    for line in shell_output.splitlines():
        name, _, value = line.partition("=")
        if value.lstrip("-").isdigit():
            values[name] = int(value)
    return values


def _get_active_window_on_linux() -> Optional[ActiveWindow]:
    if shutil.which("xdotool") is None:
        return None
    try:
        title = _run_xdotool("getwindowname")
        geometry = _parse_xdotool_geometry(_run_xdotool("getwindowgeometry", "--shell"))
    except (subprocess.SubprocessError, OSError) as error:
        LOGGER.debug("xdotool failed: %s", error)
        return None
    return ActiveWindow(
        title=title, left=geometry.get("X"), top=geometry.get("Y"),
        width=geometry.get("WIDTH"), height=geometry.get("HEIGHT"),
    )


def get_active_window() -> Optional[ActiveWindow]:
    try:
        if sys.platform == "win32":
            return _get_active_window_on_windows()
        if sys.platform.startswith("linux"):
            return _get_active_window_on_linux()
    except OSError as error:
        LOGGER.debug("Could not read the active window: %s", error)
    return None


def is_game_window(window: Optional[ActiveWindow], game_title_fragment: str) -> bool:
    return window is not None and game_title_fragment.lower() in window.title.lower()
