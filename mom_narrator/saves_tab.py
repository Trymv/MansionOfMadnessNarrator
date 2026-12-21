"""The "Game saves" tab: a list of saved games, newest first. The one picked in the list is the one the game uses."""
from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Callable, List, Optional

from .game_saves import GameIsRunningError, GameSaveEntry, GameSaveLibrary, SaveLibraryError, format_save_date

LOGGER = logging.getLogger(__name__)

IN_GAME_MARK = "\u2713"
INTRO_TEXT = ("Pick the save the game should use. Close the game first, then pick a save and start the game again. "
              "The game's progress is kept in the save it belongs to.")
INTRO_WRAP_PIXELS = 640
LIST_ROWS = 10
COLUMNS = (("in_game", "Used", 50, tk.CENTER), ("name", "Name", 170, tk.W), ("scenario", "Scenario", 170, tk.W),
           ("saved", "Last saved", 95, tk.W))


class GameSavesTab(ttk.Frame):
    def __init__(self, parent: tk.Misc, library: GameSaveLibrary, open_folder: Callable[..., None]) -> None:
        super().__init__(parent, padding=12)
        self._library = library
        self._open_folder = open_folder
        self._entries: List[GameSaveEntry] = []
        # Filling the list selects the save in the game; that must not count as the user picking it.
        self._is_filling_list = False
        self._message_text = tk.StringVar()
        # The buttons and messages come before the list, so they stay in view however tall the window is.
        ttk.Label(self, text=INTRO_TEXT, wraplength=INTRO_WRAP_PIXELS, justify=tk.LEFT).pack(anchor=tk.W)
        self._build_buttons()
        ttk.Label(self, textvariable=self._message_text, wraplength=INTRO_WRAP_PIXELS, justify=tk.LEFT,
                  padding=(0, 6, 0, 0)).pack(anchor=tk.W)
        self._save_list = self._build_save_list()

    def refresh(self) -> None:
        """Reads the saves again, for example after playing, so the dates are up to date."""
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
        save_list = ttk.Treeview(frame, columns=[column[0] for column in COLUMNS], show="headings",
                                 selectmode=tk.BROWSE, height=LIST_ROWS)
        for column_id, heading, width, anchor in COLUMNS:
            save_list.heading(column_id, text=heading, anchor=anchor)
            save_list.column(column_id, width=width, minwidth=width // 2, anchor=anchor, stretch=column_id != "in_game")
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=save_list.yview)
        save_list.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        save_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        save_list.bind("<<TreeviewSelect>>", self._on_save_picked)
        save_list.bind("<Double-1>", lambda _event: self._rename_picked_save())
        return save_list

    def _build_buttons(self) -> None:
        buttons = ttk.Frame(self)
        buttons.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(buttons, text="New save", command=self._create_new_save).pack(side=tk.LEFT)
        ttk.Button(buttons, text="Rename", command=self._rename_picked_save).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(buttons, text="Delete", command=self._delete_picked_save).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(buttons, text="Open saves folder",
                   command=lambda: self._open_folder(self._library.library_directory)).pack(side=tk.RIGHT)

    def _fill_list(self) -> None:
        self._is_filling_list = True
        self._save_list.delete(*self._save_list.get_children())
        for entry in self._entries:
            self._save_list.insert("", tk.END, iid=entry.save_id, values=(
                IN_GAME_MARK if entry.is_in_game else "", entry.name, entry.scenario, format_save_date(entry.last_saved)))
        in_game_entry = next((entry for entry in self._entries if entry.is_in_game), None)
        if in_game_entry is not None:
            self._save_list.selection_set(in_game_entry.save_id)
            self._save_list.see(in_game_entry.save_id)
        # The selection event arrives after this method returns, so the flag is cleared after it.
        self.after_idle(self._finish_filling_list)

    def _finish_filling_list(self) -> None:
        self._is_filling_list = False

    def _picked_entry(self) -> Optional[GameSaveEntry]:
        picked_ids = self._save_list.selection()
        return next((entry for entry in self._entries if picked_ids and entry.save_id == picked_ids[0]), None)

    def _on_save_picked(self, _event: object) -> None:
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

    def _rename_picked_save(self) -> None:
        picked_entry = self._picked_entry()
        if picked_entry is None:
            return
        name = simpledialog.askstring("Rename save", "New name:", initialvalue=picked_entry.name, parent=self)
        if name is None:
            return
        self._run_library_action(lambda: self._library.rename(picked_entry.save_id, name), "")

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
        self.refresh()
