"""The small settings and status window. Tkinter ships with Python on Windows and most Linux distros."""
from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from dataclasses import dataclass
from typing import Callable, Optional

from .game_saves import GameSaveLibrary, get_game_save_directory, get_save_library_directory
from .hotkeys import describe_hotkey
from .key_dialog import KeyDialog
from .paths import APP_ICON_ICO, APP_ICON_PNG
from .piper_voices import describe_piper_voice, piper_voices_for
from .read_text_panel import ReadTextPanel
from .saves_tab import GameSavesTab
from .scrollable_frame import ScrollableFrame
from .settings import (
    FEMALE_VOICE_CHOICES, MALE_VOICE_CHOICES, MAXIMUM_AUTO_READ_CHECK_SECONDS, MINIMUM_AUTO_READ_CHECK_SECONDS,
    TTS_ENGINE_ONLINE, TTS_ENGINE_PIPER, TTS_ENGINE_SYSTEM, HotkeySettings, Settings, assign_hotkey, describe_voice,
    reset_hotkeys_to_defaults, reset_to_defaults,
)
from .speech_planner import Voice
from .text_box_shortcuts import add_text_box_shortcuts

WINDOW_TITLE = "MoM Narrator"
# Where the Mac version of the game keeps its save is not known yet, so nothing may touch it.
ARE_GAME_SAVES_SUPPORTED = sys.platform != "darwin"
QUEUE_POLL_MILLISECONDS = 100
# Narrow enough for small screens, wide enough that no setting's text is cut off.
MINIMUM_WINDOW_WIDTH = 540
MINIMUM_WINDOW_HEIGHT = 240
# Room left for the taskbar and title bar when the window first opens on a small screen.
SCREEN_HEIGHT_RESERVED_PIXELS = 140
# With every section folded up, the window still opens with room to look through "What was read".
MINIMUM_OPENING_HEIGHT = 600
SLIDER_LABEL_WIDTH = 14
KEY_BUTTON_WIDTH = 8
# In the order shown in the Keys list.
KEY_ACTION_DESCRIPTIONS = {
    "read_female": "Read with a woman's voice",
    "read_male": "Read with a man's voice",
    "read_auto": "Read default (pass part at a check)",
    "read_buttons": "Read the buttons on screen",
    "read_fail": "Fail part at a pass/fail check",
    "read_both_check_parts": "Both parts at a check (one player passes, another fails)",
    "pause": "Pause / resume",
    "stop": "Stop",
}
# Shown after each key when the Keys list is folded up: "G woman, B man, ...".
KEY_SHORT_NAMES = {
    "read_female": "woman", "read_male": "man", "read_auto": "default", "read_buttons": "buttons",
    "read_fail": "fail", "read_both_check_parts": "both", "pause": "pause", "stop": "stop",
}
FOLDED_ARROW = "\u25b6"
UNFOLDED_ARROW = "\u25bc"
ENGINE_CHOICES = (("Natural (online)", TTS_ENGINE_ONLINE), ("Piper (offline, fast)", TTS_ENGINE_PIPER),
                  ("System (offline)", TTS_ENGINE_SYSTEM))
PREVIEW_SENTENCE = (
    "The door creaks open, and a cold draft carries the smell of old candles into the hall. "
    "Something is waiting in the dark."
)


@dataclass
class SliderSetting:
    label: str
    setting_name: str
    minimum: float
    maximum: float
    step: float
    value_format: str


@dataclass
class FoldableSection:
    title: str
    # The yes/no setting that remembers whether the section is open.
    setting_name: str
    build_contents: Callable[[ttk.LabelFrame], None]
    # The one line shown while the section is folded up.
    describe: Callable[[], str]
    # Shown after the title while the section is open.
    hint: str = ""


LOGGER = logging.getLogger(__name__)


class QueueLogHandler(logging.Handler):
    """Sends log lines to the window through a queue, because Tkinter is not thread safe."""

    def __init__(self, message_queue: "queue.Queue[tuple]") -> None:
        super().__init__(level=logging.INFO)
        self._message_queue = message_queue
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        self._message_queue.put(("log", self.format(record)))


def open_folder(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(folder))  # noqa: S606 - opening the user's own settings folder
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


class NarratorWindow:
    def __init__(self, settings: Settings, settings_directory: Path, on_settings_changed: Callable[[], None]) -> None:
        self._settings = settings
        self._settings_directory = settings_directory
        self._on_settings_changed = on_settings_changed
        self._message_queue: "queue.Queue[tuple]" = queue.Queue()
        self.on_preview_voice: Optional[Callable[[Voice, str], None]] = None
        # Called when Piper is chosen or a Piper voice changes, so the voice downloads and loads in time.
        self.on_piper_voices_needed: Callable[[], None] = lambda: None
        # Called after a key changes, so the new key works at once.
        self.on_hotkeys_changed: Callable[[], None] = lambda: None
        self.is_choosing_key = False
        self.root = tk.Tk()
        # Tkinter prints errors in button and slider handlers to the console, which pythonw does not have.
        self.root.report_callback_exception = lambda *error: LOGGER.error("Error in the window", exc_info=error)
        self.root.title(WINDOW_TITLE)
        self._set_window_icon()
        self.root.minsize(MINIMUM_WINDOW_WIDTH, MINIMUM_WINDOW_HEIGHT)
        self._status_text = tk.StringVar(value="Starting...")
        add_text_box_shortcuts(self.root)
        self._build_widgets()
        self._fit_window_to_screen()
        self.root.after(QUEUE_POLL_MILLISECONDS, self._process_queued_messages)

    def _set_window_icon(self) -> None:
        try:
            if sys.platform == "win32":
                # The .ico holds small sizes drawn for the title bar; Windows picks the sharpest one.
                self.root.iconbitmap(default=str(APP_ICON_ICO))
            else:
                self._icon_image = tk.PhotoImage(file=str(APP_ICON_PNG))
                self.root.iconphoto(True, self._icon_image)
        except tk.TclError as error:
            LOGGER.info("Could not set the window icon: %s", error)

    @property
    def log_handler(self) -> logging.Handler:
        return QueueLogHandler(self._message_queue)

    @property
    def is_typing_or_choosing_key(self) -> bool:
        """Letters pressed now are meant for the window, so they must not start or stop reading."""
        return self.is_choosing_key or self._read_text_panel.is_typing_search

    def show_status(self, status: str) -> None:
        """Safe to call from any thread."""
        self._message_queue.put(("status", status))

    def show_notice(self, title: str, message: str) -> None:
        """A message box, shown once the window is running. Call it from the window's own thread."""
        self.root.after_idle(lambda: messagebox.showinfo(title, message, parent=self.root))

    def run(self, on_close: Callable[[], None]) -> None:
        def close_window() -> None:
            on_close()
            self.root.destroy()

        self.root.protocol("WM_DELETE_WINDOW", close_window)
        self.root.mainloop()

    def _build_widgets(self) -> None:
        # The status stays at the top; everything below it scrolls when the window is too small.
        ttk.Label(self.root, textvariable=self._status_text, font=("TkDefaultFont", 12, "bold"),
                  padding=(12, 12, 12, 0)).pack(anchor=tk.W)
        self._tabs = ttk.Notebook(self.root)
        self._tabs.pack(fill=tk.BOTH, expand=True, padx=6, pady=(6, 6))
        self._scroll_area = ScrollableFrame(self._tabs)
        self._tabs.add(self._scroll_area, text="Narrator")
        self._saves_tab: Optional[GameSavesTab] = None
        if ARE_GAME_SAVES_SUPPORTED:
            self._add_saves_tab()
        # The saves are read when the tab is shown, and again when the window comes back to the front after playing.
        self._tabs.bind("<<NotebookTabChanged>>", lambda _event: self._refresh_saves_if_shown())
        self.root.bind("<FocusIn>", lambda event: self._refresh_saves_if_shown() if event.widget is self.root else None)
        main_frame = ttk.Frame(self._scroll_area.content, padding=(12, 0, 12, 12))
        main_frame.pack(fill=tk.BOTH, expand=True)
        # The keys and settings sit in their own frame so a reset can rebuild them with the new values.
        self._settings_frame = ttk.Frame(main_frame)
        self._settings_frame.pack(fill=tk.X)
        self._build_settings_widgets()
        self._read_text_panel = ReadTextPanel(main_frame)
        self._read_text_panel.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

    def _add_saves_tab(self) -> None:
        self._saves_tab = GameSavesTab(self._tabs, GameSaveLibrary(get_save_library_directory(),
                                                                   get_game_save_directory()), open_folder,
                                       self._settings, self._on_settings_changed)
        self._tabs.add(self._saves_tab, text="Game saves")

    def _refresh_saves_if_shown(self) -> None:
        if self._saves_tab is not None and self._tabs.select() == str(self._saves_tab):
            self._saves_tab.refresh()

    def _fit_window_to_screen(self) -> None:
        self._scroll_area.fit_to_content(MINIMUM_OPENING_HEIGHT, self.root.winfo_screenheight() - SCREEN_HEIGHT_RESERVED_PIXELS)

    def _build_settings_widgets(self) -> None:
        self._build_hotkey_list(self._settings_frame)
        self._build_options(self._settings_frame)
        self._build_voice_options(self._settings_frame)

    def _save_and_rebuild_settings_widgets(self) -> None:
        """Saves the settings and rebuilds every control, so each shows a value changed in code."""
        self._on_settings_changed()
        for widget in self._settings_frame.winfo_children():
            widget.destroy()
        self._build_settings_widgets()
        self._scroll_area.update_layout()

    def _confirm_and_reset_settings(self) -> None:
        is_confirmed = messagebox.askyesno(
            "Reset settings",
            "Are you sure you want to reset the settings to their defaults?\n\n"
            "This resets the voices, volume, speed, auto read, autosave times and the game window title. "
            "The keys stay as they are. It cannot be undone.",
            icon=messagebox.WARNING, default=messagebox.NO, parent=self.root,
        )
        if is_confirmed:
            reset_to_defaults(self._settings)
            self._save_and_rebuild_settings_widgets()
            self._refresh_saves_if_shown()
            self.show_status("Settings reset to defaults (keys kept)")

    def _confirm_and_restore_default_keys(self) -> None:
        if self._settings.hotkeys == HotkeySettings():
            self.show_status("The keys are already the defaults")
            return
        is_confirmed = messagebox.askyesno(
            "Restore default keys", "Put all keys back to their defaults (G, B, R, T, F, Shift+R, P, C)?",
            default=messagebox.NO, parent=self.root,
        )
        if is_confirmed:
            reset_hotkeys_to_defaults(self._settings)
            self._apply_changed_hotkeys()
            self.show_status("Keys back to their defaults")

    def _apply_changed_hotkeys(self) -> None:
        self.on_hotkeys_changed()
        self._save_and_rebuild_settings_widgets()

    def _choose_new_key(self, action_name: str) -> None:
        def apply_key(new_hotkey: str) -> None:
            swapped_action_name = assign_hotkey(self._settings.hotkeys, action_name, new_hotkey)
            self._apply_changed_hotkeys()
            status = f"{KEY_ACTION_DESCRIPTIONS[action_name]}: {describe_hotkey(new_hotkey)}"
            if swapped_action_name is not None:
                swapped_key = describe_hotkey(getattr(self._settings.hotkeys, swapped_action_name))
                status += f" ({KEY_ACTION_DESCRIPTIONS[swapped_action_name]} is now {swapped_key})"
            self.show_status(status)

        def stop_choosing() -> None:
            self.is_choosing_key = False

        self.is_choosing_key = True
        KeyDialog(self.root, action_name, KEY_ACTION_DESCRIPTIONS, self._settings.hotkeys,
                  on_chosen=apply_key, on_closed=stop_choosing)

    def _build_foldable_section(self, parent: ttk.Frame, section: FoldableSection) -> None:
        """A framed section whose title folds it up to a one-line summary, or opens it, when clicked."""
        is_shown = getattr(self._settings, section.setting_name)

        def toggle(_event: tk.Event) -> None:
            setattr(self._settings, section.setting_name, not is_shown)
            self._save_and_rebuild_settings_widgets()

        heading_text = (f"{UNFOLDED_ARROW} {section.title}{section.hint}" if is_shown
                        else f"{FOLDED_ARROW} {section.title} (click to show)")
        heading = ttk.Label(parent, text=heading_text, cursor="hand2")
        heading.bind("<Button-1>", toggle)
        frame = ttk.LabelFrame(parent, labelwidget=heading, padding=8)
        frame.pack(fill=tk.X, pady=(10, 0))
        if is_shown:
            section.build_contents(frame)
        else:
            summary_label = ttk.Label(frame, text=section.describe(), foreground="gray", cursor="hand2")
            summary_label.pack(anchor=tk.W)
            summary_label.bind("<Button-1>", toggle)

    def _build_hotkey_list(self, parent: ttk.Frame) -> None:
        self._build_foldable_section(parent, FoldableSection(
            "Keys", "is_keys_list_shown", self._build_hotkey_rows, self._describe_hotkeys,
            hint=" (click a key to change it)"))

    def _describe_hotkeys(self) -> str:
        return ", ".join(
            f"{describe_hotkey(getattr(self._settings.hotkeys, action_name))} {short_name}"
            for action_name, short_name in KEY_SHORT_NAMES.items()
        )

    def _build_hotkey_rows(self, frame: ttk.LabelFrame) -> None:
        for row_index, (action_name, description) in enumerate(KEY_ACTION_DESCRIPTIONS.items()):
            key = describe_hotkey(getattr(self._settings.hotkeys, action_name))
            ttk.Button(frame, text=key, width=KEY_BUTTON_WIDTH,
                       command=lambda name=action_name: self._choose_new_key(name)).grid(
                row=row_index, column=0, sticky=tk.W, pady=1)
            ttk.Label(frame, text=description).grid(row=row_index, column=1, sticky=tk.W, padx=(8, 0))
        keys = self._settings.hotkeys
        ttk.Label(frame, foreground="gray", text=(
            f"While paused, {describe_hotkey(keys.read_female)}, {describe_hotkey(keys.read_male)} or "
            f"{describe_hotkey(keys.read_auto)} also resume, in their voice."
        )).grid(row=len(KEY_ACTION_DESCRIPTIONS), column=0, columnspan=2, sticky=tk.W, pady=(4, 0))
        ttk.Button(frame, text="Restore default keys", command=self._confirm_and_restore_default_keys).grid(
            row=len(KEY_ACTION_DESCRIPTIONS) + 1, column=0, columnspan=2, sticky=tk.E, pady=(6, 0))
        frame.columnconfigure(1, weight=1)

    def _add_checkbox(self, parent: ttk.Frame, label: str, setting_name: str) -> None:
        variable = tk.BooleanVar(value=getattr(self._settings, setting_name))

        def apply_change() -> None:
            setattr(self._settings, setting_name, variable.get())
            self._on_settings_changed()

        ttk.Checkbutton(parent, text=label, variable=variable, command=apply_change).pack(anchor=tk.W)
        setattr(self, f"_{setting_name}_variable", variable)

    def _build_auto_voice_choice(self, parent: ttk.Frame) -> None:
        voice_variable = tk.StringVar(value=self._settings.auto_narrator_voice)

        def apply_voice() -> None:
            self._settings.auto_narrator_voice = voice_variable.get()
            self._on_settings_changed()

        row = ttk.Frame(parent)
        row.pack(anchor=tk.W, pady=(4, 0))
        ttk.Label(row, text="Default read voice:").pack(side=tk.LEFT)
        for label, voice in (("Man's voice", Voice.MALE), ("Woman's voice", Voice.FEMALE)):
            ttk.Radiobutton(row, text=label, value=voice.value, variable=voice_variable,
                            command=apply_voice).pack(side=tk.LEFT, padx=(8, 0))
        self._auto_voice_variable = voice_variable

    def _build_engine_choice(self, parent: ttk.Frame) -> None:
        engine_variable = tk.StringVar(value=self._settings.tts_engine)

        def apply_engine() -> None:
            self._settings.tts_engine = engine_variable.get()
            self._on_settings_changed()
            self._build_engine_voices()
            self._scroll_area.update_layout()
            self.on_piper_voices_needed()

        engine_frame = ttk.Frame(parent)
        engine_frame.pack(anchor=tk.W, pady=(6, 0))
        for label, value in ENGINE_CHOICES:
            ttk.Radiobutton(engine_frame, text=label, value=value, variable=engine_variable,
                            command=apply_engine).pack(side=tk.LEFT, padx=(0, 10))
        self._engine_variable = engine_variable

    def _add_slider(self, parent: ttk.Frame, slider_setting: SliderSetting) -> None:
        """A slider bound to a setting; the value is rounded to the step and saved on release."""
        row = ttk.Frame(parent)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text=slider_setting.label, width=SLIDER_LABEL_WIDTH).pack(side=tk.LEFT)
        variable = tk.DoubleVar(value=getattr(self._settings, slider_setting.setting_name))
        value_label = ttk.Label(row, width=7)

        def apply_value(_value: str = "") -> None:
            # Adding 0.0 turns -0.0 into 0.0, so the label never shows "-0.0".
            rounded_value = round(round(variable.get() / slider_setting.step) * slider_setting.step, 2) + 0.0
            if isinstance(getattr(self._settings, slider_setting.setting_name), int):
                rounded_value = int(rounded_value)
            setattr(self._settings, slider_setting.setting_name, rounded_value)
            value_label.configure(text=slider_setting.value_format.format(rounded_value))

        slider = ttk.Scale(row, from_=slider_setting.minimum, to=slider_setting.maximum, variable=variable,
                           command=apply_value)
        slider.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        slider.bind("<ButtonRelease-1>", lambda _event: self._on_settings_changed())
        value_label.pack(side=tk.LEFT)
        apply_value()

    def _preview(self, voice: Voice) -> None:
        if self.on_preview_voice is not None:
            self.on_preview_voice(voice, PREVIEW_SENTENCE)

    def _add_voice_picker(self, parent: ttk.Frame, voice: Voice) -> None:
        is_female = voice == Voice.FEMALE
        setting_name = "edge_female_voice" if is_female else "edge_male_voice"
        choices = list(FEMALE_VOICE_CHOICES if is_female else MALE_VOICE_CHOICES)
        current_voice = getattr(self._settings, setting_name)
        if current_voice not in choices:
            choices.insert(0, current_voice)
        voices_by_description = {describe_voice(choice): choice for choice in choices}
        row = ttk.Frame(parent)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text="Woman" if is_female else "Man", width=SLIDER_LABEL_WIDTH).pack(side=tk.LEFT)
        variable = tk.StringVar(value=describe_voice(current_voice))

        def apply_voice(_event: object = None) -> None:
            setattr(self._settings, setting_name, voices_by_description[variable.get()])
            self._on_settings_changed()

        picker = ttk.Combobox(row, textvariable=variable, values=list(voices_by_description), state="readonly",
                              width=28)
        picker.bind("<<ComboboxSelected>>", apply_voice)
        picker.pack(side=tk.LEFT, padx=8)
        ttk.Button(row, text="Preview", command=lambda: self._preview(voice)).pack(side=tk.LEFT)
        self._add_slider(parent, SliderSetting(
            "  depth",
            "edge_female_pitch_hz" if is_female else "edge_male_pitch_hz",
            minimum=-20, maximum=10, step=1, value_format="{:+d} Hz",
        ))

    def _build_options(self, parent: ttk.Frame) -> None:
        self._build_foldable_section(parent, FoldableSection(
            "Settings", "is_settings_list_shown", self._build_option_rows, self._describe_options))

    def _describe_options(self) -> str:
        auto_read = "on" if self._settings.auto_read_new_text else "off"
        return (f"Volume {self._settings.volume_percent}%, auto read {auto_read}, "
                f"default voice {self._settings.auto_narrator_voice}, speed {self._settings.speech_rate_percent:+d}%")

    def _build_option_rows(self, frame: ttk.LabelFrame) -> None:
        self._add_slider(frame, SliderSetting("Volume", "volume_percent",
                                              minimum=0, maximum=100, step=5, value_format="{:d}%"))
        self._add_checkbox(frame, "Read placement", "read_placement")
        self._add_checkbox(frame, "Stop on pass/fail checks", "stop_on_pass_fail_checks")
        self._add_checkbox(frame, "Auto read: read new text by itself", "auto_read_new_text")
        self._add_slider(frame, SliderSetting(
            "  check every", "auto_read_check_seconds",
            minimum=MINIMUM_AUTO_READ_CHECK_SECONDS, maximum=MAXIMUM_AUTO_READ_CHECK_SECONDS, step=0.1,
            value_format="{:.1f} s"))
        ttk.Label(frame, text="Lower finds new text sooner but uses more processor time.",
                  foreground="gray").pack(anchor=tk.W)
        self._build_auto_voice_choice(frame)
        self._add_checkbox(frame, f"Only react to keys and auto read while \"{self._settings.game_window_title}\" is focused",
                           "only_when_game_focused")
        self._add_slider(frame, SliderSetting("Sentence pause", "sentence_pause_seconds",
                                              minimum=-1.0, maximum=2.0, step=0.1, value_format="{:+.1f} s"))
        ttk.Label(frame, text="0 is the voice's natural pause; below 0 shortens it.",
                  foreground="gray").pack(anchor=tk.W)
        self._add_slider(frame, SliderSetting("Speed", "speech_rate_percent",
                                              minimum=-50, maximum=50, step=5, value_format="{:+d}%"))
        button_row = ttk.Frame(frame)
        button_row.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(button_row, text="Open settings folder",
                   command=lambda: open_folder(self._settings_directory)).pack(side=tk.LEFT)
        ttk.Button(button_row, text="Reset settings...",
                   command=self._confirm_and_reset_settings).pack(side=tk.RIGHT)

    def _build_voice_options(self, parent: ttk.Frame) -> None:
        self._build_foldable_section(parent, FoldableSection(
            "Voices", "is_voices_list_shown", self._build_voice_rows, self._describe_voices))

    def _describe_voices(self) -> str:
        engine = self._settings.tts_engine
        engine_label = next((label for label, value in ENGINE_CHOICES if value == engine), engine)
        if engine == TTS_ENGINE_ONLINE:
            voices = [describe_voice(self._settings.edge_male_voice), describe_voice(self._settings.edge_female_voice)]
        elif engine == TTS_ENGINE_PIPER:
            voices = [describe_piper_voice(self._settings.piper_male_voice),
                      describe_piper_voice(self._settings.piper_female_voice)]
        else:
            voices = []
        return ": ".join([engine_label, ", ".join(voices)] if voices else [engine_label])

    def _build_voice_rows(self, frame: ttk.LabelFrame) -> None:
        ttk.Label(frame, text="Voice type:").pack(anchor=tk.W)
        self._build_engine_choice(frame)
        self._engine_voices_frame = ttk.Frame(frame)
        self._engine_voices_frame.pack(fill=tk.X)
        self._build_engine_voices()

    def _build_engine_voices(self) -> None:
        """Shows the voice pickers of the chosen voice type, so Preview plays the voice being picked."""
        for widget in self._engine_voices_frame.winfo_children():
            widget.destroy()
        parent = self._engine_voices_frame
        if self._settings.tts_engine == TTS_ENGINE_PIPER:
            ttk.Label(parent, text="Piper voices run on this computer. Each downloads once (60-75 MB) the "
                                   "first time it is chosen; the online voice reads until then.",
                      foreground="gray", wraplength=500).pack(anchor=tk.W, pady=(6, 0))
            self._add_piper_voice_picker(parent, Voice.MALE)
            self._add_piper_voice_picker(parent, Voice.FEMALE)
        elif self._settings.tts_engine == TTS_ENGINE_SYSTEM:
            ttk.Label(parent, text="Uses the voices installed on this computer.",
                      foreground="gray").pack(anchor=tk.W, pady=(6, 0))
        else:
            ttk.Label(parent, text="Natural voices (lower depth = darker voice):").pack(anchor=tk.W, pady=(6, 0))
            self._add_voice_picker(parent, Voice.MALE)
            self._add_voice_picker(parent, Voice.FEMALE)

    def _add_piper_voice_picker(self, parent: ttk.Frame, voice: Voice) -> None:
        is_female = voice == Voice.FEMALE
        setting_name = "piper_female_voice" if is_female else "piper_male_voice"
        voices_by_description = {info.description: info.voice_id for info in piper_voices_for(voice)}
        descriptions_by_voice = {voice_id: description for description, voice_id in voices_by_description.items()}
        current_voice = getattr(self._settings, setting_name)
        row = ttk.Frame(parent)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text="Woman" if is_female else "Man", width=SLIDER_LABEL_WIDTH).pack(side=tk.LEFT)
        variable = tk.StringVar(value=descriptions_by_voice.get(current_voice, current_voice))

        def apply_voice(_event: object = None) -> None:
            setattr(self._settings, setting_name, voices_by_description[variable.get()])
            self._on_settings_changed()
            self.on_piper_voices_needed()

        picker = ttk.Combobox(row, textvariable=variable, values=list(voices_by_description), state="readonly",
                              width=28)
        picker.bind("<<ComboboxSelected>>", apply_voice)
        picker.pack(side=tk.LEFT, padx=8)
        ttk.Button(row, text="Preview", command=lambda: self._preview(voice)).pack(side=tk.LEFT)

    def _process_queued_messages(self) -> None:
        while not self._message_queue.empty():
            message_type, text = self._message_queue.get_nowait()
            if message_type == "status":
                self._status_text.set(text)
            else:
                self._read_text_panel.append_line(text)
        self.root.after(QUEUE_POLL_MILLISECONDS, self._process_queued_messages)
