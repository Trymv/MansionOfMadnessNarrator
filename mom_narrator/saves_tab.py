"""The "Game saves" tab: a list of saved games, newest first. The one picked in the list is the one the game uses.

Each save can be opened with its arrow to show the earlier versions that autosave kept.
"""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Callable, List, Optional, Tuple

from .autosave_panel import AutosavePanel
from .game_saves import (
    GameIsRunningError, GameSaveEntry, GameSaveLibrary, SaveLibraryError, SaveVersion, format_save_date,
    format_save_time,
)
from .settings import Settings

LOGGER = logging.getLogger(__name__)

IN_GAME_MARK = "\u2713"
INTRO_TEXT = ("Pick the save the game should use. Close the game first, then pick a save and start the game again. "
              "The game's progress is kept in the save it belongs to. The arrow shows a save's earlier versions.")
INTRO_WRAP_PIXELS = 640
LIST_ROWS = 10
# Room for the arrow and the indent of the versions below a save.
ARROW_COLUMN_WIDTH = 40
# Row ids of versions are "save id/version id"; neither part contains the separator.
VERSION_ROW_SEPARATOR = "/"
# Sets versions apart from the saves in the Name column.
VERSION_NAME_INDENT = "      "
COLUMNS = (("in_game", "Used", 50, tk.CENTER), ("name", "Name", 240, tk.W), ("scenario", "Scenario", 150, tk.W),
           ("saved", "Last saved", 130, tk.W))


class GameSavesTab(ttk.Frame):
    def __init__(self, parent: tk.Misc, library: GameSaveLibrary, open_folder: Callable[..., None],
                 settings: Settings, on_settings_changed: Callable[[], None]) -> None:
        super().__init__(parent, padding=12)
        self._library = library
        self._open_folder = open_folder
        self._entries: List[GameSaveEntry] = []
        # Filling the list selects the save in the game; that must not count as the user picking it.
        self._is_filling_list = False
        self._message_text = tk.StringVar()
        # The buttons and messages come before the list, so they stay in view however tall the window is.
        ttk.Label(self, text=INTRO_TEXT, wraplength=INTRO_WRAP_PIXELS, justify=tk.LEFT).pack(anchor=tk.W)
        self._autosave_panel = AutosavePanel(self, settings, on_settings_changed, self._message_text.set)
        self._autosave_panel.pack(fill=tk.X, pady=(10, 0))
        self._build_buttons()
        ttk.Label(self, textvariable=self._message_text, wraplength=INTRO_WRAP_PIXELS, justify=tk.LEFT,
                  padding=(0, 6, 0, 0)).pack(anchor=tk.W)
        self._save_list = self._build_save_list()

    def refresh(self) -> None:
        """Reads the saves again, for example after playing, so the dates are up to date."""
        self._autosave_panel.refresh()
        self._refresh_list()

    def _refresh_list(self) -> None:
        try:
            self._entries = self._library.list_saves()
        except (OSError, ValueError, KeyError) as error:
            LOGGER.error("Could not read the game saves: %s", error)
            self._message_text.set(f"Could not read the game saves: {error}")
            return
        self._fill_list()

    def _build_save_list(self) -> ttk.Treeview:
        frame = ttk.Frame(self)
        frame.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        save_list = ttk.Treeview(frame, columns=[column[0] for column in COLUMNS], show="tree headings",
                                 selectmode=tk.BROWSE, height=LIST_ROWS)
        save_list.column("#0", width=ARROW_COLUMN_WIDTH, minwidth=ARROW_COLUMN_WIDTH, stretch=False)
        for column_id, heading, width, anchor in COLUMNS:
            save_list.heading(column_id, text=heading, anchor=anchor)
            save_list.column(column_id, width=width, minwidth=width // 2, anchor=anchor, stretch=column_id != "in_game")
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=save_list.yview)
        save_list.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        save_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        save_list.bind("<<TreeviewSelect>>", self._on_row_picked)
        save_list.bind("<Double-1>", self._on_double_click)
        return save_list

    def _build_buttons(self) -> None:
        buttons = ttk.Frame(self)
        buttons.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(buttons, text="New save", command=self._create_new_save).pack(side=tk.LEFT)
        self._rename_button = ttk.Button(buttons, text="Rename", command=self._rename_picked_save)
        self._rename_button.pack(side=tk.LEFT, padx=(6, 0))
        self._delete_button = ttk.Button(buttons, text="Delete", command=self._delete_picked_row)
        self._delete_button.pack(side=tk.LEFT, padx=(6, 0))
        self._restore_button = ttk.Button(buttons, text="Restore version", command=self._restore_picked_version)
        self._restore_button.pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(buttons, text="Open saves folder",
                   command=lambda: self._open_folder(self._library.library_directory)).pack(side=tk.RIGHT)

    def _fill_list(self) -> None:
        self._is_filling_list = True
        opened_save_ids = {row_id for row_id in self._save_list.get_children() if self._save_list.item(row_id, "open")}
        picked_row_ids = self._save_list.selection()
        self._save_list.delete(*self._save_list.get_children())
        for entry in self._entries:
            self._save_list.insert("", tk.END, iid=entry.save_id, open=entry.save_id in opened_save_ids, values=(
                IN_GAME_MARK if entry.is_in_game else "", entry.name, entry.scenario, format_save_date(entry.last_saved)))
            self._add_version_rows(entry)
        self._select_row(picked_row_ids)
        # The selection event arrives after this method returns, so the flag is cleared after it.
        self.after_idle(self._finish_filling_list)

    def _add_version_rows(self, entry: GameSaveEntry) -> None:
        for version in entry.versions:
            self._save_list.insert(entry.save_id, tk.END, iid=_version_row_id(entry, version), values=(
                IN_GAME_MARK if version.is_current and entry.is_in_game else "", VERSION_NAME_INDENT + _describe_version(version), "",
                format_save_time(version.saved)))

    def _select_row(self, previously_picked_row_ids: Tuple[str, ...]) -> None:
        """Keeps a picked version picked, because the list is read again whenever the window gets the focus."""
        kept_row_id = next((row_id for row_id in previously_picked_row_ids
                            if VERSION_ROW_SEPARATOR in row_id and self._save_list.exists(row_id)), None)
        in_game_row_id = next((entry.save_id for entry in self._entries if entry.is_in_game), None)
        row_id = kept_row_id or in_game_row_id
        if row_id is not None:
            self._save_list.selection_set(row_id)
            if self._save_list.parent(row_id) == "" or self._save_list.item(self._save_list.parent(row_id), "open"):
                # "see" also opens the save a version belongs to, so it is only used on visible rows.
                self._save_list.see(row_id)
        self._update_buttons()

    def _finish_filling_list(self) -> None:
        self._is_filling_list = False

    def _update_buttons(self) -> None:
        is_save_picked = self._picked_entry() is not None
        self._rename_button.state(["!disabled" if is_save_picked else "disabled"])
        is_version_picked = self._picked_version() is not None
        self._delete_button.state(["!disabled" if is_save_picked or is_version_picked else "disabled"])
        self._restore_button.state(["!disabled" if is_version_picked else "disabled"])

    def _picked_version(self) -> Optional[Tuple[GameSaveEntry, SaveVersion]]:
        picked_ids = self._save_list.selection()
        return next(((entry, version) for entry in self._entries for version in entry.versions
                     if picked_ids and _version_row_id(entry, version) == picked_ids[0]), None)

    def _picked_entry(self) -> Optional[GameSaveEntry]:
        picked_ids = self._save_list.selection()
        return next((entry for entry in self._entries if picked_ids and entry.save_id == picked_ids[0]), None)

    def _on_double_click(self, event: tk.Event) -> Optional[str]:
        if self._save_list.identify_element(event.x, event.y).endswith("indicator"):
            return None
        if self._picked_version() is not None:
            self._restore_picked_version()
        else:
            self._rename_picked_save()
        # Without this, the double click would also open or close the save's list of versions.
        return "break"

    def _on_row_picked(self, _event: object) -> None:
        self._update_buttons()
        if not self._is_filling_list:
            self._explain_picked_version()
        picked_entry = self._picked_entry()
        if self._is_filling_list or picked_entry is None or picked_entry.is_in_game:
            return
        self._run_library_action(lambda: self._library.switch_to(picked_entry.save_id),
                                 f'The game now uses "{picked_entry.name}". Start the game and choose Continue.')

    def _create_new_save(self) -> None:
        name = simpledialog.askstring("New save", "Name for the new save:", parent=self)
        if name is None:
            return
        self._run_library_action(lambda: self._library.create_new_save(name),
                                 "The game now uses the new, empty save. Start a new scenario in the game to fill it.")

    def _explain_picked_version(self) -> None:
        """Picking a save switches to it at once, but a version waits for a second step, so say what that is."""
        picked = self._picked_version()
        if picked is None:
            self._message_text.set("")
            return
        entry, version = picked
        self._message_text.set(f'To go back to "{entry.name}" at {format_save_time(version.saved)}, click Restore version '
                               "or double-click the row.")

    def _restore_picked_version(self) -> None:
        picked = self._picked_version()
        if picked is None:
            return
        entry, version = picked
        self._run_library_action(
            lambda: self._library.restore_version(entry.save_id, version.version_id),
            f'The game now uses "{entry.name}" as it was at {format_save_time(version.saved)}. Start the game and choose '
            "Continue. What you had before is still in the list.")

    def _rename_picked_save(self) -> None:
        picked_entry = self._picked_entry()
        if picked_entry is None:
            return
        name = simpledialog.askstring("Rename save", "New name:", initialvalue=picked_entry.name, parent=self)
        if name is None:
            return
        self._run_library_action(lambda: self._library.rename(picked_entry.save_id, name), "")

    def _delete_picked_row(self) -> None:
        if self._picked_version() is not None:
            self._delete_picked_version()
        else:
            self._delete_picked_save()

    def _delete_picked_version(self) -> None:
        entry, version = self._picked_version()
        description = f'"{_describe_version(version)}" of "{entry.name}", saved {format_save_time(version.saved)}'
        if not messagebox.askyesno("Delete version", f"Delete {description}? It goes to the Recycle Bin. "
                                                     "The save itself and its other versions stay.", parent=self):
            return
        self._run_library_action(lambda: self._library.delete_version(entry.save_id, version.version_id),
                                 f"{description}, was moved to the Recycle Bin.")

    def _delete_picked_save(self) -> None:
        picked_entry = self._picked_entry()
        if picked_entry is None:
            return
        if picked_entry.is_in_game:
            self._message_text.set("The save the game uses cannot be deleted. Pick another save first.")
            return
        if not messagebox.askyesno("Delete save", f'Delete "{picked_entry.name}"? It goes to the Recycle Bin.',
                                   parent=self):
            return
        self._run_library_action(lambda: self._library.delete(picked_entry.save_id),
                                 f'"{picked_entry.name}" was moved to the Recycle Bin.')

    def _run_library_action(self, action: Callable[[], object], done_message: str) -> None:
        """Runs a change to the saves, shows what happened, and shows the list as it is afterwards."""
        try:
            action()
            self._message_text.set(done_message)
        except (GameIsRunningError, SaveLibraryError) as error:
            self._message_text.set(str(error))
        except OSError as error:
            LOGGER.error("Could not change the game saves: %s", error)
            self._message_text.set(f"Could not change the game saves: {error}")
        self._refresh_list()


def _describe_version(version: SaveVersion) -> str:
    if version.round_number is not None:
        return f"Round {version.round_number}"
    if version.kept_before_restore_of is not None:
        return f"Before restore of {format_save_time(version.kept_before_restore_of)}"
    return "Before a restore"


def _version_row_id(entry: GameSaveEntry, version: SaveVersion) -> str:
    return f"{entry.save_id}{VERSION_ROW_SEPARATOR}{version.version_id}"
