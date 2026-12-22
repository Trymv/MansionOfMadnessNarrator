"""Keeps several saved games for Mansions of Madness and puts the chosen one where the game looks for it.

The game has room for one saved game: three files in its SavedGame folder. The library keeps a copy of each
save in a folder of its own and remembers which one is in the game. Choosing another save first copies the
game's files back to the save they belong to, so no progress is lost, and then puts the chosen save's files
in the game's folder. Steam Cloud does not sync these files, so the swap stays as it is.

The autosave mod keeps earlier versions of the save in the game in "Autosaves", next to the SavedGame folder. They
belong to the save the game uses, so they move along with it when another save is chosen.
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
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

LOGGER = logging.getLogger(__name__)

SAVE_FILE_NAMES = ("MoM_SaveGame", "Log", "GameData.dat")
# The file that changes every time the game saves; its time is shown as "last saved".
MAIN_SAVE_FILE_NAME = "MoM_SaveGame"
SUMMARY_FILE_NAME = "GameData.dat"
LIBRARY_FILE_NAME = "library.json"
ORIGINAL_BACKUP_FOLDER_NAME = "original-game-save"
DELETED_FOLDER_NAME = "deleted"
PARTIAL_COPY_SUFFIX = ".mom-narrator-part"
AUTOSAVES_FOLDER_NAME = "Autosaves"
# The mod names each autosave's folder by its time; round.txt inside holds the round number.
AUTOSAVE_FOLDER_FORMAT = "%Y-%m-%d_%H-%M-%S"
ROUND_FILE_NAME = "round.txt"
# In a version kept by a restore: the id of the version that was restored then.
RESTORED_VERSION_FILE_NAME = "restored-version.txt"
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
class SaveVersion:
    version_id: str
    saved: datetime
    # None when the round is not known, as for a version kept when an older one was restored.
    round_number: Optional[int]
    # True when this is exactly what the save holds now.
    is_current: bool
    # For a version kept when another one was restored: the time of the one that was restored.
    kept_before_restore_of: Optional[datetime] = None


@dataclass(frozen=True)
class GameSaveEntry:
    save_id: str
    name: str
    scenario: str
    # None for a save that has not been played yet.
    last_saved: Optional[datetime]
    is_in_game: bool
    # Newest first.
    versions: Tuple[SaveVersion, ...] = ()


def format_save_date(moment: Optional[datetime]) -> str:
    if moment is None:
        return "not played yet"
    return f"{moment.year}-{MONTH_ABBREVIATIONS[moment.month - 1]}-{moment.day:02d}"


def format_save_time(moment: datetime) -> str:
    return f"{format_save_date(moment)} {moment:%H:%M}"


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


def _save_fingerprint(directory: Path) -> Optional[Tuple[int, int]]:
    """Copies keep the time of the file they were made from, so the same size and time means the same save."""
    save_file = directory / MAIN_SAVE_FILE_NAME
    if not save_file.exists():
        return None
    # Whole seconds, because not every file system and copy keeps the fractions.
    return save_file.stat().st_size, int(save_file.stat().st_mtime)


def _list_version_directories(history_directory: Path) -> List[Path]:
    """Leaves out folders the mod has not finished yet, which do not have a time as their name."""
    if not history_directory.is_dir():
        return []
    return [folder for folder in history_directory.iterdir()
            if _parse_version_time(folder.name) is not None and _has_save_files(folder)]


def _parse_version_time(folder_name: str) -> Optional[datetime]:
    try:
        return datetime.strptime(folder_name, AUTOSAVE_FOLDER_FORMAT)
    except ValueError:
        return None


def _read_round_number(version_directory: Path) -> Optional[int]:
    try:
        return int((version_directory / ROUND_FILE_NAME).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def _read_restored_version_time(version_directory: Path) -> Optional[datetime]:
    try:
        return _parse_version_time((version_directory / RESTORED_VERSION_FILE_NAME).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def _move_versions(source_history: Path, target_history: Path) -> None:
    for version_directory in _list_version_directories(source_history):
        target_directory = target_history / version_directory.name
        if not target_directory.exists():
            target_history.mkdir(parents=True, exist_ok=True)
            shutil.move(str(version_directory), str(target_directory))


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
        self._put_in_game(library, save_id)
        LOGGER.info("The game now uses the save %s", self._find_save(library, save_id)["name"])

    def create_new_save(self, name: str) -> str:
        """An empty save that the game uses from now on, so the next new game in the game goes into it."""
        self._refuse_while_game_runs()
        library = self._load_library()
        self._copy_game_save_back(library)
        save_id = self._add_save(library, name)
        self._put_in_game(library, save_id)
        return save_id

    def restore_version(self, save_id: str, version_id: str) -> None:
        """Puts an earlier version of a save in the game. What the save holds now stays available as a version."""
        self._refuse_while_game_runs()
        self.switch_to(save_id)
        version_directory = next((folder for folder in self._version_directories(save_id, is_in_game=True)
                                  if folder.name == version_id), None)
        if version_directory is None:
            raise SaveLibraryError("That version no longer exists")
        self._keep_game_save_as_version(restored_version_id=version_id)
        copy_save_files(version_directory, self._game_save_directory)
        LOGGER.info("Restored the version of %s", version_id)

    def rename(self, save_id: str, name: str) -> None:
        library = self._load_library()
        self._find_save(library, save_id)["name"] = _clean_name(name)
        self._write_library(library)

    def delete(self, save_id: str) -> None:
        library = self._load_library()
        save = self._find_save(library, save_id)
        if save_id == library["active_save_id"]:
            raise SaveLibraryError("The save the game uses cannot be deleted; choose another save first")
        self._remove_folder(self._save_directory(save_id), save_id)
        library["saves"].remove(save)
        self._write_library(library)

    def delete_version(self, save_id: str, version_id: str) -> None:
        """The save itself stays as it is, also when it holds the same as the deleted version."""
        library = self._load_library()
        self._find_save(library, save_id)
        is_in_game = save_id == library["active_save_id"]
        version_directories = [folder for folder in self._version_directories(save_id, is_in_game)
                               if folder.name == version_id]
        if not version_directories:
            raise SaveLibraryError("That version no longer exists")
        for version_directory in version_directories:
            self._remove_folder(version_directory, f"{save_id}-{version_id}")

    def _remove_folder(self, folder: Path, name_when_kept: str) -> None:
        if not folder.exists() or self._trash(folder):
            return
        # Without a trash, the folder is kept in "deleted" so it can still be brought back by hand.
        deleted_directory = self._library_directory / DELETED_FOLDER_NAME
        deleted_directory.mkdir(parents=True, exist_ok=True)
        shutil.move(str(folder), str(deleted_directory / f"{name_when_kept}-{self._clock():%Y%m%d%H%M%S}"))

    def _refuse_while_game_runs(self) -> None:
        if self._check_game_running():
            raise GameIsRunningError("Close Mansions of Madness first, then choose the save")

    def _copy_game_save_back(self, library: Dict) -> None:
        if library["active_save_id"] is not None:
            save_directory = self._save_directory(library["active_save_id"])
            copy_save_files(self._game_save_directory, save_directory)
            _move_versions(self._game_history_directory, save_directory / AUTOSAVES_FOLDER_NAME)

    def _put_in_game(self, library: Dict, save_id: str) -> None:
        save_directory = self._save_directory(save_id)
        copy_save_files(save_directory, self._game_save_directory)
        library["active_save_id"] = save_id
        self._write_library(library)
        _move_versions(save_directory / AUTOSAVES_FOLDER_NAME, self._game_history_directory)

    @property
    def _game_history_directory(self) -> Path:
        """Where the autosave mod writes: next to the game's SavedGame folder."""
        return self._game_save_directory.parent / AUTOSAVES_FOLDER_NAME

    def _version_directories(self, save_id: str, is_in_game: bool) -> List[Path]:
        """A move that was interrupted can leave versions in both places, so both count for the save in the game."""
        version_directories = _list_version_directories(self._save_directory(save_id) / AUTOSAVES_FOLDER_NAME)
        if is_in_game:
            version_directories += _list_version_directories(self._game_history_directory)
        return sorted(version_directories, key=lambda folder: folder.name, reverse=True)

    def _keep_game_save_as_version(self, restored_version_id: str) -> None:
        current = _save_fingerprint(self._game_save_directory)
        kept_versions = _list_version_directories(self._game_history_directory)
        if current is None or any(_save_fingerprint(folder) == current for folder in kept_versions):
            return
        version_directory = self._free_version_directory()
        copy_save_files(self._game_save_directory, version_directory)
        (version_directory / RESTORED_VERSION_FILE_NAME).write_text(restored_version_id, encoding="ascii")

    def _free_version_directory(self) -> Path:
        """Named after the time of the save, or the next free second if an autosave already has that name."""
        saved = _modified_time(self._game_save_directory / MAIN_SAVE_FILE_NAME)
        version_directory = self._game_history_directory / saved.strftime(AUTOSAVE_FOLDER_FORMAT)
        while version_directory.exists():
            saved += timedelta(seconds=1)
            version_directory = self._game_history_directory / saved.strftime(AUTOSAVE_FOLDER_FORMAT)
        return version_directory

    def _describe_versions(self, save_id: str, files_directory: Path, is_in_game: bool) -> Tuple[SaveVersion, ...]:
        current = _save_fingerprint(files_directory)
        return tuple(SaveVersion(folder.name, _parse_version_time(folder.name), _read_round_number(folder),
                                 _save_fingerprint(folder) == current, _read_restored_version_time(folder))
                     for folder in self._version_directories(save_id, is_in_game))

    def _describe(self, save: Dict, library: Dict) -> GameSaveEntry:
        is_in_game = save["id"] == library["active_save_id"]
        # The game's own files are newer than the library's copy of the save it is using.
        files_directory = self._game_save_directory if is_in_game else self._save_directory(save["id"])
        scenario = read_scenario_name(files_directory / SUMMARY_FILE_NAME) or ""
        return GameSaveEntry(save["id"], save["name"], scenario, _modified_time(files_directory / MAIN_SAVE_FILE_NAME),
                             is_in_game, self._describe_versions(save["id"], files_directory, is_in_game))

    def _save_directory(self, save_id: str) -> Path:
        return self._library_directory / save_id

    def _load_library(self) -> Dict:
        library_file = self._library_directory / LIBRARY_FILE_NAME
        if not library_file.exists():
            return self._start_library()
        library = json.loads(library_file.read_text(encoding="utf-8"))
        if library["active_save_id"] is None and _has_save_files(self._game_save_directory):
            # The library was started before the first game was played; without an entry, "New save" would empty it.
            self._add_game_save(library)
            self._write_library(library)
        return library

    def _start_library(self) -> Dict:
        """The first time, the game's current save becomes the first entry (and a spare copy is kept)."""
        library: Dict = {"active_save_id": None, "saves": []}
        if _has_save_files(self._game_save_directory):
            copy_save_files(self._game_save_directory, self._library_directory / ORIGINAL_BACKUP_FOLDER_NAME)
            self._add_game_save(library)
        self._write_library(library)
        return library

    def _add_game_save(self, library: Dict) -> None:
        scenario = read_scenario_name(self._game_save_directory / SUMMARY_FILE_NAME)
        save_id = self._add_save(library, scenario or "My save")
        copy_save_files(self._game_save_directory, self._save_directory(save_id))
        library["active_save_id"] = save_id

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
