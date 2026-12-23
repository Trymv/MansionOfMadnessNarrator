"""A frame whose contents scroll up and down when the window is too small to show them all."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

LINUX_WHEEL_UP_BUTTON = 4
LINUX_WHEEL_DOWN_BUTTON = 5
SCROLL_UNITS_PER_WHEEL_STEP = 3


class ScrollableFrame(ttk.Frame):
    """Put widgets in .content. When there is room to spare, .content grows to fill it, so a widget packed
    with expand=True still stretches; when there is too little, a scroll bar appears."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        background = ttk.Style().lookup("TFrame", "background") or None
        self._canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=background)
        self._scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._scrollbar.set)
        self.content = ttk.Frame(self._canvas)
        self._content_window = self._canvas.create_window(0, 0, window=self.content, anchor=tk.NW)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._is_scrollbar_shown = False
        self.content.bind("<Configure>", self._fit_content_to_view)
        self._canvas.bind("<Configure>", self._fit_content_to_view)
        self._bind_mouse_wheel()

    def fit_to_content(self, minimum_height: int, maximum_height: int) -> None:
        """Asks for enough room to show everything, within these limits. The maximum counts most."""
        self.update_idletasks()
        self._canvas.configure(width=self.content.winfo_reqwidth(),
                               height=min(max(self.content.winfo_reqheight(), minimum_height), maximum_height))

    def _is_content_taller_than_view(self) -> bool:
        return self.content.winfo_reqheight() > self._canvas.winfo_height()

    def update_layout(self) -> None:
        """Call after adding or removing widgets. The content's height is set by the canvas, so Tkinter sends no
        <Configure> event when only the height it needs changes, and the scroll bar would not appear."""
        self.update_idletasks()
        self._fit_content_to_view()

    def _fit_content_to_view(self, _event: object = None) -> None:
        view_height = self._canvas.winfo_height()
        content_height = max(self.content.winfo_reqheight(), view_height)
        self._canvas.itemconfigure(self._content_window, width=self._canvas.winfo_width(), height=content_height)
        self._canvas.configure(scrollregion=(0, 0, self._canvas.winfo_width(), content_height))
        self._show_scrollbar_if_needed()

    def _show_scrollbar_if_needed(self) -> None:
        should_show = self._is_content_taller_than_view()
        if should_show and not self._is_scrollbar_shown:
            self._scrollbar.pack(side=tk.RIGHT, fill=tk.Y, before=self._canvas)
        elif not should_show and self._is_scrollbar_shown:
            self._scrollbar.pack_forget()
            self._canvas.yview_moveto(0)
        self._is_scrollbar_shown = should_show

    def _bind_mouse_wheel(self) -> None:
        # A drop-down list would otherwise change its choice while the wheel scrolls past it.
        self.bind_class("TCombobox", "<MouseWheel>", lambda _event: None)
        if sys.platform.startswith("linux"):
            self.bind_all("<Button-4>", self._on_mouse_wheel, add="+")
            self.bind_all("<Button-5>", self._on_mouse_wheel, add="+")
        else:
            self.bind_all("<MouseWheel>", self._on_mouse_wheel, add="+")

    def _is_inside_content(self, widget: object) -> bool:
        return isinstance(widget, tk.Misc) and str(widget).startswith(str(self))

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        # A text box scrolls itself; the window scrolls only for the rest of its contents.
        if isinstance(event.widget, tk.Text) or not self._is_inside_content(event.widget):
            return
        if not self._is_content_taller_than_view():
            return
        self._canvas.yview_scroll(_wheel_direction(event) * SCROLL_UNITS_PER_WHEEL_STEP, "units")


def _wheel_direction(event: tk.Event) -> int:
    """-1 to scroll up, 1 to scroll down."""
    if getattr(event, "num", None) == LINUX_WHEEL_UP_BUTTON:
        return -1
    if getattr(event, "num", None) == LINUX_WHEEL_DOWN_BUTTON:
        return 1
    return -1 if event.delta > 0 else 1
