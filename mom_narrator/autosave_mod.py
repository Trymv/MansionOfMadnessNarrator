"""Installs and removes the autosave mod in the game's folder, and gives it its settings.

The mod is our own small DLL (source in autosave_mod/). Unity Doorstop, a single winhttp.dll that the game loads by
itself, starts it. Doorstop is downloaded from its official release and checked before it is used.
"""
from __future__ import annotations

import hashlib
import io
import logging
import shutil
import ssl
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .game_saves import is_game_running
from .paths import AUTOSAVE_MOD_DLL
from .settings import Settings

LOGGER = logging.getLogger(__name__)

DOORSTOP_URL = "https://github.com/NeighTools/UnityDoorstop/releases/download/v4.6.0/doorstop_win_release_4.6.0.zip"
DOORSTOP_SHA256 = "d423e73e4a92cb168565ac53031f04082daa17133057e53c24343d580c260b25"
# The game is a 32-bit program, also on 64-bit Windows.
DOORSTOP_MEMBER = "x86/winhttp.dll"
DOWNLOAD_TIMEOUT_SECONDS = 30
LOADER_FILE_NAME = "winhttp.dll"
LOADER_CONFIG_FILE_NAME = "doorstop_config.ini"
MOD_FOLDER_NAME = "MomNarratorAutosave"
MOD_SETTINGS_FILE_NAME = "settings.ini"
LOADER_CONFIG = f"""[General]
enabled=true
target_assembly={MOD_FOLDER_NAME}\\{AUTOSAVE_MOD_DLL.name}
redirect_output_log=false
ignore_disable_switch=false
"""


class AutosaveModError(RuntimeError):
    """Its text is shown to the user."""


def download_doorstop() -> bytes:
    try:
        with urllib.request.urlopen(DOORSTOP_URL, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
            return response.read()
    except (urllib.error.URLError, ssl.SSLError, OSError) as error:
        LOGGER.warning("Could not download %s: %s", DOORSTOP_URL, error)
        raise AutosaveModError(f"Could not download the mod loader from GitHub: {error}") from error


def extract_loader(archive: bytes) -> bytes:
    if hashlib.sha256(archive).hexdigest() != DOORSTOP_SHA256:
        raise AutosaveModError("The downloaded mod loader is not the expected file, so it was not used")
    with zipfile.ZipFile(io.BytesIO(archive)) as opened_archive:
        return opened_archive.read(DOORSTOP_MEMBER)


class AutosaveMod:
    def __init__(self, game_folder: Path, check_game_running: Callable[[], bool] = is_game_running,
                 download: Callable[[], bytes] = download_doorstop) -> None:
        self._game_folder = game_folder
        self._mod_folder = game_folder / MOD_FOLDER_NAME
        self._check_game_running = check_game_running
        self._download = download

    @property
    def is_installed(self) -> bool:
        return self._is_our_loader_config() and (self._game_folder / LOADER_FILE_NAME).is_file() \
            and self._installed_dll.is_file()

    @property
    def is_outdated(self) -> bool:
        return self.is_installed and self._installed_dll.read_bytes() != AUTOSAVE_MOD_DLL.read_bytes()

    def install(self, settings: Settings) -> None:
        """Also updates an installed mod. The loader comes last, so a half-finished install never runs."""
        self._refuse_while_game_runs()
        self._refuse_other_mod_loader()
        loader = extract_loader(self._download())
        try:
            self._mod_folder.mkdir(exist_ok=True)
            shutil.copyfile(AUTOSAVE_MOD_DLL, self._installed_dll)
            self.write_settings(settings)
            (self._game_folder / LOADER_CONFIG_FILE_NAME).write_text(LOADER_CONFIG, encoding="ascii")
            (self._game_folder / LOADER_FILE_NAME).write_bytes(loader)
        except OSError as error:
            raise AutosaveModError(f"Could not write to the game's folder: {error}") from error
        LOGGER.info("Installed the autosave mod in %s", self._game_folder)

    def remove(self) -> None:
        """Takes away only what install added. The autosaves are kept: they are not in the game's folder."""
        self._refuse_while_game_runs()
        if not self._is_our_loader_config():
            raise AutosaveModError("The autosave mod is not installed in this folder")
        try:
            (self._game_folder / LOADER_FILE_NAME).unlink(missing_ok=True)
            (self._game_folder / LOADER_CONFIG_FILE_NAME).unlink()
            shutil.rmtree(self._mod_folder, ignore_errors=False)
        except OSError as error:
            raise AutosaveModError(f"Could not remove the mod from the game's folder: {error}") from error
        LOGGER.info("Removed the autosave mod from %s", self._game_folder)

    def write_settings(self, settings: Settings) -> None:
        """The mod reads the file again when it changes, so this also works while the game runs."""
        mod_settings = (f"IsEnabled={str(settings.autosave_enabled).lower()}\n"
                        f"MinutesBetweenSaves={settings.autosave_minutes}\n"
                        f"SavesToKeep={settings.autosaves_to_keep}\n")
        settings_path = self._mod_folder / MOD_SETTINGS_FILE_NAME
        if not settings_path.exists() or settings_path.read_text(encoding="ascii") != mod_settings:
            settings_path.write_text(mod_settings, encoding="ascii")

    @property
    def _installed_dll(self) -> Path:
        return self._mod_folder / AUTOSAVE_MOD_DLL.name

    def _is_our_loader_config(self) -> bool:
        try:
            loader_config = (self._game_folder / LOADER_CONFIG_FILE_NAME).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return AUTOSAVE_MOD_DLL.name in loader_config

    def _refuse_while_game_runs(self) -> None:
        if self._check_game_running():
            raise AutosaveModError("Close Mansions of Madness first")

    def _refuse_other_mod_loader(self) -> None:
        loader_files = (self._game_folder / LOADER_FILE_NAME, self._game_folder / LOADER_CONFIG_FILE_NAME)
        if any(file.exists() for file in loader_files) and not self._is_our_loader_config():
            raise AutosaveModError("Another mod loader (winhttp.dll) is already in the game's folder. "
                                   "Remove it first; the two cannot be used together.")
