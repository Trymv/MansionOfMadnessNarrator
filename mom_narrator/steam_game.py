"""Finds the folder where Steam installed Mansions of Madness."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Iterable, List, Optional

from .game_saves import GAME_PROGRAM_FILE_NAME

GAME_FOLDER_NAME = "Mansions of Madness"
STEAM_REGISTRY_KEY = r"Software\Valve\Steam"
# Lines such as:  "path"  "D:\\Games\\Steam"
LIBRARY_PATH_PATTERN = re.compile(r'"path"\s+"([^"]+)"')


def is_game_folder(folder: Path) -> bool:
    return (folder / GAME_PROGRAM_FILE_NAME).is_file()


def find_game_folder(chosen_folder: str = "", steam_folders: Optional[Iterable[Path]] = None) -> Optional[Path]:
    """The folder the user pointed out if the game is (still) there, otherwise the one in Steam's libraries."""
    if chosen_folder and is_game_folder(Path(chosen_folder)):
        return Path(chosen_folder)
    steam_folders = _find_steam_folders() if steam_folders is None else steam_folders
    candidates = (library / "steamapps" / "common" / GAME_FOLDER_NAME
                  for steam_folder in steam_folders for library in _list_libraries(steam_folder))
    return next((candidate for candidate in candidates if is_game_folder(candidate)), None)


def _list_libraries(steam_folder: Path) -> List[Path]:
    try:
        library_list = (steam_folder / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [steam_folder]
    other_libraries = [Path(path.replace("\\\\", "\\")) for path in LIBRARY_PATH_PATTERN.findall(library_list)]
    return [steam_folder] + other_libraries


def _find_steam_folders() -> List[Path]:
    if sys.platform == "win32":
        return _find_steam_folders_on_windows()
    home = Path.home()
    return [home / ".steam" / "steam", home / ".local" / "share" / "Steam",
            home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"]


def _find_steam_folders_on_windows() -> List[Path]:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STEAM_REGISTRY_KEY) as steam_key:
            return [Path(winreg.QueryValueEx(steam_key, "SteamPath")[0])]
    except OSError:
        return []
