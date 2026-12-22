"""The Autosave part of the Game saves tab: installing the autosave mod and choosing how often it saves."""
from __future__ import annotations

import logging
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from .autosave_mod import AutosaveMod, AutosaveModError
from .settings import MAXIMUM_AUTOSAVE_MINUTES, MAXIMUM_AUTOSAVES_TO_KEEP, Settings
from .steam_game import find_game_folder, is_game_folder

LOGGER = logging.getLogger(__name__)

RESULT_POLL_MILLISECONDS = 100
NUMBER_BOX_WIDTH = 5
HELP_TEXT = """Mansions of Madness only saves between phases and when you quit, and each save replaces the last one. \
Autosave saves the game every few minutes while you play, and keeps the earlier versions so you can go back.

Install does this, with the game closed:
\u2022 Downloads a small mod loader (Unity Doorstop, 34 KB) from its official GitHub page and checks it.
\u2022 Adds winhttp.dll, doorstop_config.ini and the folder MomNarratorAutosave to the game's folder. \
None of the game's own files are changed.

When it saves:
\u2022 Only when the game's own "Save and quit" is available: in the investigator phase, with no message open. \
Otherwise it waits until then.
\u2022 Not while you are away: nothing is saved until you have clicked or pressed a key.
\u2022 MoM Narrator does not have to be open.

To go back: close the game, open a save in the list with its arrow, pick a version and click Restore version. \
Put the figures and cards on the table back yourself.

Remove takes the added files away again. Your autosaves are kept."""
LINUX_HELP_TEXT = """

On Linux, also set this as the game's launch options in Steam:
WINEDLLOVERRIDES="winhttp=n,b" %command%"""


class AutosavePanel(ttk.LabelFrame):
    def __init__(self, parent: tk.Misc, settings: Settings, on_settings_changed: Callable[[], None],
                 show_message: Callable[[str], None],
                 create_mod: Callable[[Path], AutosaveMod] = AutosaveMod) -> None:
        super().__init__(parent, text="Autosave", padding=8)
        self._settings = settings
        self._on_settings_changed = on_settings_changed
        self._show_message = show_message
        self._create_mod = create_mod
        self._mod: Optional[AutosaveMod] = None
        self._is_working = False
        self._results: "queue.Queue[str]" = queue.Queue()
        self._state_text = tk.StringVar()
        self._is_enabled = tk.BooleanVar()
        self._minutes = tk.StringVar()
        self._saves_to_keep = tk.StringVar()
        self._build_install_row()
        self._build_settings_row()

    def refresh(self) -> None:
        game_folder = find_game_folder(self._settings.game_folder)
        self._mod = self._create_mod(game_folder) if game_folder is not None else None
        self._show_settings()
        self._send_settings_to_mod()
        self._update_controls()

    def _build_install_row(self) -> None:
        row = ttk.Frame(self)
        row.pack(fill=tk.X)
        self._install_button = ttk.Button(row, text="Install", command=self._install)
        self._install_button.pack(side=tk.LEFT)
        ttk.Button(row, text="?", width=2, command=self._show_help).pack(side=tk.LEFT, padx=(4, 0))
        self._remove_button = ttk.Button(row, text="Remove", command=self._confirm_and_remove)
        self._remove_button.pack(side=tk.LEFT, padx=(6, 0))
        self._locate_button = ttk.Button(row, text="Locate game...", command=self._locate_game)
        self._locate_button.pack(side=tk.LEFT, padx=(6, 0))
        ttk.Label(row, textvariable=self._state_text).pack(side=tk.LEFT, padx=(10, 0))

    def _build_settings_row(self) -> None:
        row = ttk.Frame(self)
        row.pack(fill=tk.X, pady=(8, 0))
        self._enabled_box = ttk.Checkbutton(row, text="Save every", variable=self._is_enabled,
                                            command=self._apply_settings)
        self._enabled_box.pack(side=tk.LEFT)
        self._minutes_box = self._add_number_box(row, self._minutes, MAXIMUM_AUTOSAVE_MINUTES)
        ttk.Label(row, text="minutes, and keep the last").pack(side=tk.LEFT)
        self._keep_box = self._add_number_box(row, self._saves_to_keep, MAXIMUM_AUTOSAVES_TO_KEEP)
        ttk.Label(row, text="autosaves of each save").pack(side=tk.LEFT)

    def _add_number_box(self, row: ttk.Frame, variable: tk.StringVar, maximum: int) -> ttk.Spinbox:
        number_box = ttk.Spinbox(row, from_=1, to=maximum, textvariable=variable, width=NUMBER_BOX_WIDTH,
                                 command=self._apply_settings)
        number_box.pack(side=tk.LEFT, padx=6)
        number_box.bind("<Return>", lambda _event: self._apply_settings())
        number_box.bind("<FocusOut>", lambda _event: self._apply_settings())
        return number_box

    def _show_settings(self) -> None:
        self._is_enabled.set(self._settings.autosave_enabled)
        self._minutes.set(str(self._settings.autosave_minutes))
        self._saves_to_keep.set(str(self._settings.autosaves_to_keep))

    def _apply_settings(self) -> None:
        previous_values = self._setting_values()
        self._settings.autosave_enabled = self._is_enabled.get()
        self._settings.autosave_minutes = _read_number(self._minutes, previous_values[1], MAXIMUM_AUTOSAVE_MINUTES)
        self._settings.autosaves_to_keep = _read_number(self._saves_to_keep, previous_values[2],
                                                        MAXIMUM_AUTOSAVES_TO_KEEP)
        self._show_settings()
        if self._setting_values() != previous_values:
            self._on_settings_changed()
            self._send_settings_to_mod()

    def _setting_values(self) -> tuple:
        return self._settings.autosave_enabled, self._settings.autosave_minutes, self._settings.autosaves_to_keep

    def _send_settings_to_mod(self) -> None:
        if self._is_working or self._mod is None or not self._mod.is_installed:
            return
        try:
            self._mod.write_settings(self._settings)
        except OSError as error:
            LOGGER.warning("Could not give the autosave mod its settings: %s", error)
            self._show_message(f"Could not change the autosave settings in the game's folder: {error}")

    def _update_controls(self) -> None:
        is_installed = self._mod is not None and self._mod.is_installed
        can_install = self._mod is not None and (not is_installed or self._mod.is_outdated)
        self._install_button.configure(text="Update" if is_installed and can_install else "Install")
        _enable(self._install_button, can_install and not self._is_working)
        _enable(self._locate_button, not self._is_working)
        for control in (self._remove_button, self._enabled_box, self._minutes_box, self._keep_box):
            _enable(control, is_installed and not self._is_working)
        self._state_text.set(self._describe_state(is_installed, can_install))

    def _describe_state(self, is_installed: bool, can_install: bool) -> str:
        if self._is_working:
            return "Working..."
        if self._mod is None:
            return "Game not found: click Locate game..."
        if is_installed:
            return "Installed, update available" if can_install else "Installed"
        return "Not installed"

    def _show_help(self) -> None:
        help_text = HELP_TEXT if sys.platform == "win32" else HELP_TEXT + LINUX_HELP_TEXT
        messagebox.showinfo("Autosave", help_text, parent=self)

    def _locate_game(self) -> None:
        chosen_folder = filedialog.askdirectory(title="Choose the folder with Mansions of Madness.exe", parent=self)
        if not chosen_folder:
            return
        if not is_game_folder(Path(chosen_folder)):
            self._show_message("Mansions of Madness.exe is not in that folder. In Steam, right-click the game and "
                               "choose Manage > Browse local files to see where it is.")
            return
        self._settings.game_folder = chosen_folder
        self._on_settings_changed()
        self._show_message(f"Found the game in {chosen_folder}")
        self.refresh()

    def _install(self) -> None:
        self._run_in_background(lambda: self._mod.install(self._settings),
                                "Autosave is installed. It starts the next time you start the game.")

    def _confirm_and_remove(self) -> None:
        if messagebox.askyesno("Remove autosave", "Remove autosave from the game? Your autosaves are kept.",
                               parent=self):
            self._run_in_background(self._mod.remove, "Autosave was removed from the game. Your autosaves are kept.")

    def _run_in_background(self, action: Callable[[], None], done_message: str) -> None:
        """Downloading can take a while, and the window must not freeze meanwhile."""
        def run_action() -> None:
            try:
                action()
                self._results.put(done_message)
            except AutosaveModError as error:
                self._results.put(str(error))
            except Exception as error:  # without a result the panel would stay on "Working..."
                LOGGER.exception("The autosave mod could not be changed")
                self._results.put(f"That did not work: {error}")

        self._is_working = True
        self._update_controls()
        threading.Thread(target=run_action, name="autosave-mod", daemon=True).start()
        self.after(RESULT_POLL_MILLISECONDS, self._show_result_when_ready)

    def _show_result_when_ready(self) -> None:
        try:
            message = self._results.get_nowait()
        except queue.Empty:
            self.after(RESULT_POLL_MILLISECONDS, self._show_result_when_ready)
            return
        self._is_working = False
        self._show_message(message)
        self.refresh()


def _enable(control: ttk.Widget, is_enabled: bool) -> None:
    control.state(["!disabled" if is_enabled else "disabled"])


def _read_number(variable: tk.StringVar, previous_value: int, maximum: int) -> int:
    try:
        return min(max(int(variable.get()), 1), maximum)
    except ValueError:
        return previous_value
