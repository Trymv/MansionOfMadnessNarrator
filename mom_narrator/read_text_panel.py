"""The "What was read" list, with a search bar to find text from earlier."""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk
from typing import List, Optional, Tuple

MAXIMUM_LINES = 2000
VISIBLE_LINES = 8
SEARCH_BOX_WIDTH = 24
MATCH_TAG = "match"
CURRENT_MATCH_TAG = "current_match"
MATCH_COLOR = "#ffe99a"
CURRENT_MATCH_COLOR = "#ff9d3b"
OLDER_ARROW = "\u25b2"
NEWER_ARROW = "\u25bc"
SMALL_BUTTON_WIDTH = 3

# Where a match starts and ends, as Tkinter text positions such as "12.4" (line 12, character 4).
TextRange = Tuple[str, str]


def find_matches(text: str, search_text: str) -> List[TextRange]:
    """Every place where search_text occurs, ignoring upper and lower case, from top to bottom."""
    if not search_text:
        return []
    pattern = re.compile(re.escape(search_text), re.IGNORECASE)
    return [
        (f"{line_number}.{match.start()}", f"{line_number}.{match.end()}")
        for line_number, line in enumerate(text.split("\n"), start=1)
        for match in pattern.finditer(line)
    ]


class ReadTextPanel(ttk.LabelFrame):
    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, text="What was read", padding=4)
        # The reading keys are ordinary letters, so they must not work while the user types in the search box.
        self.is_typing_search = False
        self._matches: List[TextRange] = []
        self._current_index = 0
        self._search_text = tk.StringVar()
        self._match_count_text = tk.StringVar()
        self._build_search_bar()
        self._build_text()
        self._search_text.trace_add("write", lambda *_arguments: self._search_from_newest())

    def _build_search_bar(self) -> None:
        bar = ttk.Frame(self)
        bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(bar, text="Search:").pack(side=tk.LEFT)
        self._search_box = ttk.Entry(bar, textvariable=self._search_text, width=SEARCH_BOX_WIDTH)
        self._search_box.pack(side=tk.LEFT, padx=(6, 6))
        self._older_button = ttk.Button(bar, text=OLDER_ARROW, width=SMALL_BUTTON_WIDTH, command=self.show_older_match)
        self._older_button.pack(side=tk.LEFT)
        self._newer_button = ttk.Button(bar, text=NEWER_ARROW, width=SMALL_BUTTON_WIDTH, command=self.show_newer_match)
        self._newer_button.pack(side=tk.LEFT, padx=(2, 8))
        ttk.Label(bar, textvariable=self._match_count_text, foreground="gray").pack(side=tk.LEFT)
        for older_key in ("<Return>", "<Up>"):
            self._search_box.bind(older_key, lambda _event: self.show_older_match())
        for newer_key in ("<Shift-Return>", "<Down>"):
            self._search_box.bind(newer_key, lambda _event: self.show_newer_match())
        self._search_box.bind("<Escape>", self._clear_search)
        self._search_box.bind("<FocusIn>", lambda _event: self._set_typing(True))
        self._search_box.bind("<FocusOut>", lambda _event: self._set_typing(False))
        # Tkinter keeps the focus in a text box when something without focus, such as a label, is clicked.
        self.winfo_toplevel().bind("<Button-1>", self._leave_search_box_on_click_elsewhere, add="+")
        self._enable_arrows()

    def _build_text(self) -> None:
        self._text = tk.Text(self, height=VISIBLE_LINES, wrap=tk.WORD, state=tk.DISABLED)
        self._text.tag_configure(MATCH_TAG, background=MATCH_COLOR, foreground="black")
        self._text.tag_configure(CURRENT_MATCH_TAG, background=CURRENT_MATCH_COLOR, foreground="black")
        scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self._text.yview)
        self._text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self._text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def append_line(self, line: str) -> None:
        self._text.configure(state=tk.NORMAL)
        self._text.insert(tk.END, line + "\n")
        line_count = int(self._text.index("end-1c").split(".")[0])
        if line_count > MAXIMUM_LINES:
            self._text.delete("1.0", f"{line_count - MAXIMUM_LINES}.0")
        self._text.configure(state=tk.DISABLED)
        if self._search_text.get():
            self._search_again_keeping_place()
        else:
            self._text.see(tk.END)

    def show_older_match(self) -> None:
        self._move_to_match(-1)

    def show_newer_match(self) -> None:
        self._move_to_match(1)

    def _set_typing(self, is_typing: bool) -> None:
        self.is_typing_search = is_typing

    def _leave_search_box_on_click_elsewhere(self, event: tk.Event) -> None:
        if self.is_typing_search and event.widget is not self._search_box:
            self._text.focus_set()

    def _clear_search(self, _event: Optional[tk.Event] = None) -> None:
        self._search_text.set("")
        self._text.focus_set()

    def _search_from_newest(self) -> None:
        self._find_and_mark_matches()
        self._current_index = len(self._matches) - 1
        self._show_current_match()
        if not self._search_text.get():
            self._text.see(tk.END)

    def _search_again_keeping_place(self) -> None:
        """New text must not move the list away from the match the user is looking at."""
        # Tkinter moves the tag along when old lines are removed from the top.
        current_range = self._text.tag_ranges(CURRENT_MATCH_TAG)
        self._find_and_mark_matches()
        match_starts = [start for start, _end in self._matches]
        if current_range and str(current_range[0]) in match_starts:
            self._current_index = match_starts.index(str(current_range[0]))
            self._describe_matches()
        else:
            self._current_index = len(self._matches) - 1
            self._show_current_match()

    def _find_and_mark_matches(self) -> None:
        self._matches = find_matches(self._text.get("1.0", "end-1c"), self._search_text.get())
        self._text.tag_remove(MATCH_TAG, "1.0", tk.END)
        if self._matches:
            # All at once: thousands of separate calls would make typing slow.
            self._text.tag_add(MATCH_TAG, *(position for match in self._matches for position in match))
        self._enable_arrows()

    def _move_to_match(self, step: int) -> None:
        if self._matches:
            self._current_index = (self._current_index + step) % len(self._matches)
            self._show_current_match()

    def _show_current_match(self) -> None:
        self._text.tag_remove(CURRENT_MATCH_TAG, "1.0", tk.END)
        if self._matches:
            start, end = self._matches[self._current_index]
            self._text.tag_add(CURRENT_MATCH_TAG, start, end)
            self._text.see(start)
        self._describe_matches()

    def _describe_matches(self) -> None:
        if not self._search_text.get():
            self._match_count_text.set("")
        elif not self._matches:
            self._match_count_text.set("Not found")
        else:
            self._match_count_text.set(f"{self._current_index + 1} of {len(self._matches)}")

    def _enable_arrows(self) -> None:
        state = "!disabled" if self._matches else "disabled"
        self._older_button.state([state])
        self._newer_button.state([state])
