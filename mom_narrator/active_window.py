"""Finds the title, position and program of the window that has keyboard focus.

Windows uses the Win32 API, a Mac its own window list. Linux (X11) uses the xdotool command when it is installed.
When the active window cannot be found, None is returned and the app assumes the game is active.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

LOGGER = logging.getLogger(__name__)

XDOTOOL_TIMEOUT_SECONDS = 2
DWM_EXTENDED_FRAME_BOUNDS = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAXIMUM_PATH_CHARACTERS = 32768
# The game's program is "Mansions of Madness.exe" (also under Proton on Linux). Matching the program rather than
# the window title keeps a browser tab such as "Mansions Of Madness 2E : r/MansionsOfMadness2E" from counting.
GAME_PROGRAM_NAME = "mansions of madness"
# On a Mac the program can have another name, but Steam always installs it in this folder.
GAME_STEAM_FOLDER = "/steamapps/common/mansions of madness/"
PATH_SEPARATOR_PATTERN = re.compile(r"[\\/]")


@dataclass
class ActiveWindow:
    title: str
    left: Optional[int] = None
    top: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    # The file path of the window's program, or None when it could not be found out.
    program_path: Optional[str] = None
    # True when this is MoM Narrator itself. Only known on a Mac, which does not tell the window's title.
    is_own_window: bool = False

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
        program_path=_get_windows_program_path(window_handle),
    )


def _get_windows_program_path(window_handle) -> Optional[str]:
    import ctypes
    from ctypes import wintypes

    process_id = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(window_handle, ctypes.byref(process_id))
    process_handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process_id.value)
    if not process_handle:
        return None
    try:
        path_buffer = ctypes.create_unicode_buffer(MAXIMUM_PATH_CHARACTERS)
        path_length = wintypes.DWORD(MAXIMUM_PATH_CHARACTERS)
        is_found = ctypes.windll.kernel32.QueryFullProcessImageNameW(
            process_handle, 0, path_buffer, ctypes.byref(path_length))
        return path_buffer.value if is_found else None
    finally:
        ctypes.windll.kernel32.CloseHandle(process_handle)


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


def _get_linux_program_path() -> Optional[str]:
    """The first word of the active window's command line; for a Proton game it is the Windows path of the .exe."""
    try:
        process_id = _run_xdotool("getwindowpid")
        with open(f"/proc/{process_id}/cmdline", "rb") as command_line_file:
            first_argument = command_line_file.read().split(b"\0")[0]
    except (subprocess.SubprocessError, OSError) as error:
        LOGGER.debug("Could not find the active window's program: %s", error)
        return None
    return first_argument.decode(errors="replace") or None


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
        width=geometry.get("WIDTH"), height=geometry.get("HEIGHT"), program_path=_get_linux_program_path(),
    )


def _get_active_window_on_mac() -> Optional[ActiveWindow]:
    from .mac_window import find_front_program

    program = find_front_program()
    if program is None:
        return None
    window = ActiveWindow(title=program.name, program_path=program.path, is_own_window=program.process_id == os.getpid())
    if program.window_bounds is not None:
        window.left, window.top = round(program.window_bounds["X"]), round(program.window_bounds["Y"])
        window.width, window.height = round(program.window_bounds["Width"]), round(program.window_bounds["Height"])
    return window


def get_active_window() -> Optional[ActiveWindow]:
    try:
        if sys.platform == "win32":
            return _get_active_window_on_windows()
        if sys.platform.startswith("linux"):
            return _get_active_window_on_linux()
        if sys.platform == "darwin":
            return _get_active_window_on_mac()
    except OSError as error:
        LOGGER.debug("Could not read the active window: %s", error)
    return None


def program_name(program_path: str) -> str:
    """The file name without ".exe", in lower case: "D:\\Games\\Mansions of Madness.exe" -> "mansions of madness"."""
    file_name = PATH_SEPARATOR_PATTERN.split(program_path)[-1].lower()
    return file_name[:-len(".exe")] if file_name.endswith(".exe") else file_name


def is_game_window(window: Optional[ActiveWindow], game_title_fragment: str) -> bool:
    """The game's own program; the window title only counts when the program could not be found out."""
    if window is None:
        return False
    if window.program_path is not None:
        name = program_name(window.program_path)
        is_in_game_folder = GAME_STEAM_FOLDER in window.program_path.replace("\\", "/").lower()
        return is_in_game_folder or GAME_PROGRAM_NAME in name or game_title_fragment.lower() in name
    return game_title_fragment.lower() in window.title.lower()
