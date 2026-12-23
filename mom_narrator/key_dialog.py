"""The small window that asks for a new key when a key is clicked in the Keys list."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, Optional

from .hotkeys import describe_hotkey, hotkey_from_key_press
from .settings import HotkeySettings, find_action_using_key

SHIFT_STATE_MASK = 0x0001
CONTROL_STATE_MASK = 0x0004
# Tkinter reports Alt as bit 17 on Windows and as Mod1 (bit 3) on Linux. On a Mac, Mod1 is Command and Mod2 Option.
ALT_STATE_MASKS = {"win32": 0x20000, "darwin": 0x0008 | 0x0010}
ALT_STATE_MASK = ALT_STATE_MASKS.get(sys.platform, 0x0008)
HINT_TEXT = "Press a letter, a digit (also on the number pad, with Num Lock on), or Shift and a letter."
KEY_FONT = ("TkDefaultFont", 22, "bold")
OFFSET_FROM_PARENT_PIXELS = 60


class KeyDialog:
    """Shows the pressed key; OK calls on_chosen with it, Cancel or closing the window keeps the old key."""

    def __init__(self, parent: tk.Misc, action_name: str, action_descriptions: Dict[str, str],
                 hotkeys: HotkeySettings, on_chosen: Callable[[str], None], on_closed: Callable[[], None]) -> None:
        self._action_name = action_name
        self._action_descriptions = action_descriptions
        self._hotkeys = hotkeys
        self._on_chosen = on_chosen
        self._on_closed = on_closed
        self._chosen_hotkey = getattr(hotkeys, action_name)
        self._window = tk.Toplevel(parent)
        self._window.title("Change key")
        self._window.transient(parent)
        self._window.resizable(False, False)
        self._key_text = tk.StringVar(value=describe_hotkey(self._chosen_hotkey))
        self._message_text = tk.StringVar(value=HINT_TEXT)
        self._build_widgets()
        self._window.geometry(f"+{parent.winfo_rootx() + OFFSET_FROM_PARENT_PIXELS}"
                              f"+{parent.winfo_rooty() + OFFSET_FROM_PARENT_PIXELS}")
        self._window.protocol("WM_DELETE_WINDOW", self._cancel)
        self._window.bind("<KeyPress>", self._on_key_press)
        self._window.grab_set()
        self._window.focus_force()

    def _build_widgets(self) -> None:
        frame = ttk.Frame(self._window, padding=14)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text=f"New key for: {self._action_descriptions[self._action_name]}").pack(anchor=tk.W)
        ttk.Label(frame, textvariable=self._key_text, font=KEY_FONT).pack(pady=10)
        ttk.Label(frame, textvariable=self._message_text, foreground="gray", wraplength=320,
                  justify=tk.LEFT).pack(anchor=tk.W)
        button_row = ttk.Frame(frame)
        button_row.pack(fill=tk.X, pady=(12, 0))
        # Buttons take no keyboard focus, so Space or a letter pressed for the new key never clicks one.
        ttk.Button(button_row, text="Cancel", command=self._cancel, takefocus=False).pack(side=tk.RIGHT)
        ttk.Button(button_row, text="OK", command=self._accept, takefocus=False).pack(side=tk.RIGHT, padx=(0, 8))

    def _on_key_press(self, event: tk.Event) -> None:
        if event.state & (CONTROL_STATE_MASK | ALT_STATE_MASK):
            self._message_text.set("Ctrl and Alt cannot be used. " + HINT_TEXT)
            return
        hotkey = hotkey_from_key_press(event.keysym, is_shift_held=bool(event.state & SHIFT_STATE_MASK),
                                       key_code=event.keycode)
        if hotkey is not None:
            self._show_chosen_hotkey(hotkey)

    def _show_chosen_hotkey(self, hotkey: str) -> None:
        self._chosen_hotkey = hotkey
        self._key_text.set(describe_hotkey(hotkey))
        self._message_text.set(self._describe_conflict(hotkey) or "Press OK to use this key.")

    def _describe_conflict(self, hotkey: str) -> Optional[str]:
        other_action_name = find_action_using_key(self._hotkeys, hotkey)
        if other_action_name is None or other_action_name == self._action_name:
            return None
        old_key = describe_hotkey(getattr(self._hotkeys, self._action_name))
        return (f"{describe_hotkey(hotkey)} is already used for \"{self._action_descriptions[other_action_name]}\". "
                f"With OK, that gets {old_key} instead.")

    def _accept(self) -> None:
        self._close()
        self._on_chosen(self._chosen_hotkey)

    def _cancel(self) -> None:
        self._close()

    def _close(self) -> None:
        self._window.grab_release()
        self._window.destroy()
        self._on_closed()
