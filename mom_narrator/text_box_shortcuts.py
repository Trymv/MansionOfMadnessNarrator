"""Keyboard shortcuts that people expect in every text box, but that Tkinter does not have on Windows."""
from __future__ import annotations

import re
import sys
import tkinter as tk

# ttk's text and number boxes, and the plain text box in Tkinter's own "type a name" window.
TEXT_BOX_CLASSES = ("TEntry", "TSpinbox", "Entry")
LAST_WORD_PATTERN = re.compile(r"\S*\s*$")
FIRST_WORD_PATTERN = re.compile(r"^\s*\S*")
STOP_OTHER_BINDINGS = "break"


def find_word_start(text: str, cursor_index: int) -> int:
    """Where the word before the cursor starts, counting the spaces after it as part of it."""
    return LAST_WORD_PATTERN.search(text[:cursor_index]).start()


def find_word_end(text: str, cursor_index: int) -> int:
    return cursor_index + FIRST_WORD_PATTERN.match(text[cursor_index:]).end()


def _delete_selection_or_range(text_box: tk.Entry, start: int, end: int) -> str:
    if text_box.selection_present():
        text_box.delete(tk.SEL_FIRST, tk.SEL_LAST)
    else:
        text_box.delete(start, end)
    return STOP_OTHER_BINDINGS


def _delete_word_before_cursor(event: tk.Event) -> str:
    cursor_index = event.widget.index(tk.INSERT)
    return _delete_selection_or_range(event.widget, find_word_start(event.widget.get(), cursor_index), cursor_index)


def _delete_word_after_cursor(event: tk.Event) -> str:
    cursor_index = event.widget.index(tk.INSERT)
    return _delete_selection_or_range(event.widget, cursor_index, find_word_end(event.widget.get(), cursor_index))


def _select_all(event: tk.Event) -> str:
    event.widget.selection_range(0, tk.END)
    event.widget.icursor(tk.END)
    return STOP_OTHER_BINDINGS


def add_text_box_shortcuts(root: tk.Misc) -> None:
    actions_by_key = {
        "<Control-BackSpace>": _delete_word_before_cursor,
        "<Control-Delete>": _delete_word_after_cursor,
        "<Control-a>": _select_all,
        # With Caps Lock on, Tkinter reports the capital letter.
        "<Control-A>": _select_all,
    }
    if sys.platform != "darwin":  # on a Mac, Option and A types a letter
        actions_by_key.update({"<Alt-a>": _select_all, "<Alt-A>": _select_all})
    for text_box_class in TEXT_BOX_CLASSES:
        for key, action in actions_by_key.items():
            root.bind_class(text_box_class, key, action)
