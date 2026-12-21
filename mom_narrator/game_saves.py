"""Keeps several saved games for Mansions of Madness and puts the chosen one where the game looks for it.

The game has room for one saved game: three files in its SavedGame folder. The library keeps a copy of each
save in a folder of its own and remembers which one is in the game. Choosing another save first copies the
game's files back to the save they belong to, so no progress is lost, and then puts the chosen save's files
in the game's folder. Steam Cloud does not sync these files, so the swap stays as it is.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

LOGGER = logging.getLogger(__name__)

SAVE_FILE_NAMES = ("MoM_SaveGame", "Log", "GameData.dat")
# The file that changes every time the game saves; its time is shown as "last saved".
MAIN_SAVE_FILE_NAME = "MoM_SaveGame"
SUMMARY_FILE_NAME = "GameData.dat"
LIBRARY_FILE_NAME = "library.json"
ORIGINAL_BACKUP_FOLDER_NAME = "original-game-save"
DELETED_FOLDER_NAME = "deleted"
PARTIAL_COPY_SUFFIX = ".mom-narrator-part"
GAME_PROGRAM_FILE_NAME = "Mansions of Madness.exe"
STEAM_APP_ID = "478980"
GAME_DATA_PATH = Path("AppData", "LocalLow", "Fantasy Flight Games", "Mansions of Madness Second Edition", "SavedGame")
# English month names, so the date reads the same whatever language Windows uses: "2026-Dec-21".
MONTH_ABBREVIATIONS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# In GameData.dat (a .NET BinaryFormatter file) each text value is a 0x06 record: a 4-byte id, a one-byte
# length and the text. The first text after the last field name is the scenario: "Cycle of Eternity 02B".
SUMMARY_TEXT_RECORD_PATTERN = re.compile(rb"\x06.{4}([\x01-\x7f])", re.DOTALL)
LAST_SUMMARY_FIELD_NAME = b"ClientVersion"
WINDOWS_CREATE_NO_WINDOW = 0x08000000
GAME_CHECK_TIMEOUT_SECONDS = 5


class GameIsRunningError(RuntimeError):
    pass


class SaveLibraryError(RuntimeError):
    pass


@dataclass(frozen=True)
class GameSaveEntry:
    save_id: str
    name: str
    scenario: str
    # None for a save that has not been played yet.
    last_saved: Optional[datetime]
    is_in_game: bool


def format_save_date(moment: Optional[datetime]) -> str:
    if moment is None:
        return "not played yet"
    return f"{moment.year}-{MONTH_ABBREVIATIONS[moment.month - 1]}-{moment.day:02d}"


def get_game_save_directory() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("USERPROFILE", str(Path.home()))) / GAME_DATA_PATH
    return _find_proton_game_save_directory()


def _find_proton_game_save_directory() -> Path:
    """On Linux the game runs in Proton, which keeps its own Windows user folder per game."""
    steam_roots = (Path.home() / ".steam" / "steam", Path.home() / ".local" / "share" / "Steam",
                   Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam")
    candidates = [root / "steamapps" / "compatdata" / STEAM_APP_ID / "pfx" / "drive_c" / "users" / "steamuser"
                  / GAME_DATA_PATH for root in steam_roots]
    return next((candidate for candidate in candidates if candidate.exists()), candidates[0])


def get_save_library_directory() -> Path:
    """Next to the installed app but outside its folder, so updating the app keeps the saves."""
    if sys.platform == "win32":
        base_directory = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    else:
        base_directory = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    return base_directory / "mom-narrator" / "saves"


def is_game_running() -> bool:
    try:
        if sys.platform == "win32":
            return _is_game_running_on_windows()
        return _is_game_running_on_linux()
    except (OSError, subprocess.SubprocessError) as error:
        LOGGER.warning("Could not check whether the game is running: %s", error)
        return False


def _is_game_running_on_windows() -> bool:
    completed = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {GAME_PROGRAM_FILE_NAME}", "/NH"], capture_output=True, text=True,
        timeout=GAME_CHECK_TIMEOUT_SECONDS, creationflags=WINDOWS_CREATE_NO_WINDOW,
    )
    return GAME_PROGRAM_FILE_NAME.lower() in completed.stdout.lower()


def _is_game_running_on_linux() -> bool:
    wanted = GAME_PROGRAM_FILE_NAME.encode()
    return any(wanted in _read_command_line(process_folder) for process_folder in Path("/proc").glob("[0-9]*"))


def _read_command_line(process_folder: Path) -> bytes:
    try:
        return (process_folder / "cmdline").read_bytes()
    except OSError:
        return b""


def read_scenario_name(summary_path: Path) -> Optional[str]:
    try:
        data = summary_path.read_bytes()
    except OSError:
        return None
    start = data.find(LAST_SUMMARY_FIELD_NAME)
    if start < 0:
        return None
    for match in SUMMARY_TEXT_RECORD_PATTERN.finditer(data, start + len(LAST_SUMMARY_FIELD_NAME)):
        text_start = match.end()
        text = data[text_start:text_start + match.group(1)[0]]
        if text.isascii() and text.decode().isprintable():
            return text.decode()
    return None


def move_to_trash(path: Path) -> bool:
    """Moves a folder to the Recycle Bin (Windows) or the desktop's trash (Linux). False if that is not possible."""
    try:
        if sys.platform == "win32":
            return _move_to_recycle_bin(path)
        if shutil.which("gio"):
            return subprocess.run(["gio", "trash", str(path)], timeout=GAME_CHECK_TIMEOUT_SECONDS).returncode == 0
    except (OSError, subprocess.SubprocessError) as error:
        LOGGER.warning("Could not move %s to the trash: %s", path, error)
    return False


def _move_to_recycle_bin(path: Path) -> bool:
    import ctypes
    from ctypes import wintypes

    class FileOperation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    delete_operation = 3
    # Allow undo (Recycle Bin), no questions, no progress window, no error pop-ups.
    flags = 0x0040 | 0x0010 | 0x0004 | 0x0400
    operation = FileOperation(None, delete_operation, str(path) + "\0", None, flags, False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation)) == 0


def _modified_time(path: Path) -> Optional[datetime]:
    return datetime.fromtimestamp(path.stat().st_mtime) if path.exists() else None


def _has_save_files(directory: Path) -> bool:
    return (directory / MAIN_SAVE_FILE_NAME).exists()


def copy_save_files(source_directory: Path, target_directory: Path) -> None:
    """Makes target hold exactly the source's save files, with their times (so "last saved" stays right).
    Each file is copied under a temporary name first, so a failed copy never leaves half a file behind."""
    target_directory.mkdir(parents=True, exist_ok=True)
    for file_name in SAVE_FILE_NAMES:
        source_file = source_directory / file_name
        target_file = target_directory / file_name
        if source_file.exists():
            partial_file = target_directory / (file_name + PARTIAL_COPY_SUFFIX)
            shutil.copy2(source_file, partial_file)
            os.replace(partial_file, target_file)
        elif target_file.exists():
            target_file.unlink()


class GameSaveLibrary:
    def __init__(self, library_directory: Path, game_save_directory: Path,
                 check_game_running: Callable[[], bool] = is_game_running,
                 trash: Callable[[Path], bool] = move_to_trash,
                 clock: Callable[[], datetime] = datetime.now) -> None:
        self._library_directory = library_directory
        self._game_save_directory = game_save_directory
        self._check_game_running = check_game_running
        self._trash = trash
        self._clock = clock

    @property
    def library_directory(self) -> Path:
        return self._library_directory

    def list_saves(self) -> List[GameSaveEntry]:
        """Newest first. A save that has not been played yet counts from when it was made."""
        library = self._load_library()
        entries = [self._describe(save, library) for save in library["saves"]]
        created_times = {save["id"]: datetime.fromisoformat(save["created"]) for save in library["saves"]}
        return sorted(entries, key=lambda entry: entry.last_saved or created_times[entry.save_id], reverse=True)

    def switch_to(self, save_id: str) -> None:
        library = self._load_library()
        self._find_save(library, save_id)
        if save_id == library["active_save_id"]:
            return
        self._refuse_while_game_runs()
        self._copy_game_save_back(library)
        copy_save_files(self._save_directory(save_id), self._game_save_directory)
        library["active_save_id"] = save_id
        self._write_library(library)
        LOGGER.info("The game now uses the save %s", self._find_save(library, save_id)["name"])

    def create_new_save(self, name: str) -> str:
        """An empty save that the game uses from now on, so the next new game in the game goes into it."""
        self._refuse_while_game_runs()
        library = self._load_library()
        self._copy_game_save_back(library)
        save_id = self._add_save(library, name)
        copy_save_files(self._save_directory(save_id), self._game_save_directory)
        library["active_save_id"] = save_id
        self._write_library(library)
        return save_id

    def rename(self, save_id: str, name: str) -> None:
        library = self._load_library()
        self._find_save(library, save_id)["name"] = _clean_name(name)
        self._write_library(library)

    def delete(self, save_id: str) -> None:
        library = self._load_library()
        save = self._find_save(library, save_id)
        if save_id == library["active_save_id"]:
            raise SaveLibraryError("The save the game uses cannot be deleted; choose another save first")
        self._remove_save_folder(save_id)
        library["saves"].remove(save)
        self._write_library(library)

    def _remove_save_folder(self, save_id: str) -> None:
        save_directory = self._save_directory(save_id)
        if not save_directory.exists() or self._trash(save_directory):
            return
        # Without a trash, the folder is kept in "deleted" so it can still be brought back by hand.
        deleted_directory = self._library_directory / DELETED_FOLDER_NAME
        deleted_directory.mkdir(parents=True, exist_ok=True)
        shutil.move(str(save_directory), str(deleted_directory / f"{save_id}-{self._clock():%Y%m%d%H%M%S}"))

    def _refuse_while_game_runs(self) -> None:
        if self._check_game_running():
            raise GameIsRunningError("Close Mansions of Madness first, then choose the save")

    def _copy_game_save_back(self, library: Dict) -> None:
        if library["active_save_id"] is not None:
            copy_save_files(self._game_save_directory, self._save_directory(library["active_save_id"]))

    def _describe(self, save: Dict, library: Dict) -> GameSaveEntry:
        is_in_game = save["id"] == library["active_save_id"]
        # The game's own files are newer than the library's copy of the save it is using.
        files_directory = self._game_save_directory if is_in_game else self._save_directory(save["id"])
        scenario = read_scenario_name(files_directory / SUMMARY_FILE_NAME) or ""
        return GameSaveEntry(save["id"], save["name"], scenario, _modified_time(files_directory / MAIN_SAVE_FILE_NAME),
                             is_in_game)

    def _save_directory(self, save_id: str) -> Path:
        return self._library_directory / save_id

    def _load_library(self) -> Dict:
        library_file = self._library_directory / LIBRARY_FILE_NAME
        if library_file.exists():
            return json.loads(library_file.read_text(encoding="utf-8"))
        return self._start_library()

    def _start_library(self) -> Dict:
        """The first time, the game's current save becomes the first entry (and a spare copy is kept)."""
        library: Dict = {"active_save_id": None, "saves": []}
        if _has_save_files(self._game_save_directory):
            copy_save_files(self._game_save_directory, self._library_directory / ORIGINAL_BACKUP_FOLDER_NAME)
            scenario = read_scenario_name(self._game_save_directory / SUMMARY_FILE_NAME)
            save_id = self._add_save(library, scenario or "My save")
            copy_save_files(self._game_save_directory, self._save_directory(save_id))
            library["active_save_id"] = save_id
        self._write_library(library)
        return library

    def _add_save(self, library: Dict, name: str) -> str:
        save_id = uuid.uuid4().hex[:12]
        self._save_directory(save_id).mkdir(parents=True, exist_ok=True)
        library["saves"].append({"id": save_id, "name": _clean_name(name), "created": self._clock().isoformat()})
        return save_id

    @staticmethod
    def _find_save(library: Dict, save_id: str) -> Dict:
        save = next((save for save in library["saves"] if save["id"] == save_id), None)
        if save is None:
            raise SaveLibraryError("That save no longer exists")
        return save

    def _write_library(self, library: Dict) -> None:
        self._library_directory.mkdir(parents=True, exist_ok=True)
        library_file = self._library_directory / LIBRARY_FILE_NAME
        partial_file = self._library_directory / (LIBRARY_FILE_NAME + PARTIAL_COPY_SUFFIX)
        partial_file.write_text(json.dumps(library, indent=2), encoding="utf-8")
        os.replace(partial_file, library_file)


def _clean_name(name: str) -> str:
    return " ".join(name.split()) or "Unnamed save"
