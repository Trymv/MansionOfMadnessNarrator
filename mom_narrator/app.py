"""Starts MoM Narrator: the window, the global hotkeys and the reading pipeline."""
from __future__ import annotations

import faulthandler
import logging
import sys
import threading
from pathlib import Path
from typing import List, Optional

from .active_window import get_active_window, is_game_window
from .gui import WINDOW_TITLE, NarratorWindow
from .hotkeys import HotkeyListener
from .icon_detector import load_icon_templates
from .paths import ICON_DIRECTORY
from .reader_controller import ReaderController
from .screen_capture import capture_screen
from .screen_text import ScreenTextReader
from .settings import Settings, get_settings_directory, load_settings, save_settings
from .single_instance import acquire_single_instance_lock
from .speech_planner import ReadingMode, SpeechOptions, SpeechSegment, Voice, plan_speech
from .tts_engines import TextToSpeech

LOGGER = logging.getLogger("mom_narrator")
LOG_FILE_NAME = "mom-narrator.log"
# faulthandler writes to this file when the process crashes, so it must stay open for the app's lifetime.
_crash_log_file = None


def configure_logging(settings_directory: Path) -> None:
    settings_directory.mkdir(parents=True, exist_ok=True)
    handlers: List[logging.Handler] = [logging.FileHandler(settings_directory / LOG_FILE_NAME, encoding="utf-8")]
    # pythonw (no console window) has no stderr to write to.
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    # comtypes logs every COM cache lookup at INFO level.
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    log_errors_from_all_threads()
    record_native_crashes(settings_directory)


def log_errors_from_all_threads() -> None:
    """Without a console, an error in a background thread would otherwise leave no trace."""
    def log_thread_error(hook_arguments: threading.ExceptHookArgs) -> None:
        thread_name = hook_arguments.thread.name if hook_arguments.thread else "unknown"
        LOGGER.error("Error in thread %s", thread_name,
                     exc_info=(hook_arguments.exc_type, hook_arguments.exc_value, hook_arguments.exc_traceback))

    threading.excepthook = log_thread_error


def record_native_crashes(settings_directory: Path) -> None:
    """A crash inside native code (audio, OCR) closes the app without a Python error; faulthandler still
    writes where each thread was to the log, so the cause can be found."""
    global _crash_log_file
    _crash_log_file = open(settings_directory / LOG_FILE_NAME, "a", encoding="utf-8")  # noqa: SIM115
    faulthandler.enable(_crash_log_file, all_threads=True)


def enable_dpi_awareness() -> None:
    """Without this, Windows scales coordinates on high-DPI screens and screenshots miss part of the game."""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


class ScreenReadingPipeline:
    """Screenshot -> OCR -> sentences. The OCR models load in the background at startup."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._screen_text_reader: Optional[ScreenTextReader] = None
        self._reader_ready = threading.Event()
        threading.Thread(target=self._load_reader, name="load-ocr", daemon=True).start()

    def _load_reader(self) -> None:
        from .ocr_engine import OcrEngine

        ocr_engine = OcrEngine()
        ocr_engine.warm_up()
        self._screen_text_reader = ScreenTextReader(ocr_engine, load_icon_templates(ICON_DIRECTORY))
        self._reader_ready.set()
        LOGGER.info("Text recognition is ready.")

    def capture_segments(self) -> List[SpeechSegment]:
        self._reader_ready.wait()
        active_window = get_active_window()
        game_window = active_window if is_game_window(active_window, self._settings.game_window_title) else None
        image = capture_screen(game_window, self._settings.monitor_index)
        screen_text = self._screen_text_reader.read_screen_text(image)
        LOGGER.info("Found text: %s | buttons: %s", screen_text.main_text, screen_text.button_labels)
        return plan_speech(screen_text, SpeechOptions(
            should_read_placement=self._settings.read_placement,
            ignored_button_labels=self._settings.ignored_button_labels,
            button_pause_seconds=self._settings.button_pause_seconds,
            sentence_pause_seconds=self._settings.sentence_pause_seconds,
            comma_pause_seconds=self._settings.comma_pause_seconds,
            should_stop_on_checks=self._settings.stop_on_pass_fail_checks,
        ))


def build_key_filter(settings: Settings, window: NarratorWindow):
    def should_handle_keys() -> bool:
        if not settings.only_when_game_focused:
            return True
        active_window = get_active_window()
        if active_window is None:
            return True
        is_allowed = is_game_window(active_window, settings.game_window_title) or active_window.title == WINDOW_TITLE
        if not is_allowed:
            window.show_status(f"Key ignored: \"{active_window.title}\" is not the game window")
        return is_allowed

    return should_handle_keys


def show_message_box(title: str, message: str, is_error: bool) -> None:
    """The desktop shortcut starts the app without a console, so messages must appear in a window."""
    import tkinter
    from tkinter import messagebox

    root = tkinter.Tk()
    root.withdraw()
    if is_error:
        messagebox.showerror(title, message)
    else:
        messagebox.showinfo(title, message)
    root.destroy()


def main() -> None:
    settings_directory = get_settings_directory()
    configure_logging(settings_directory)
    if not acquire_single_instance_lock(settings_directory):
        LOGGER.info("Another copy of MoM Narrator is already running")
        show_message_box(WINDOW_TITLE, "MoM Narrator is already running.", is_error=False)
        return
    try:
        run_app(settings_directory)
    except Exception:  # report any startup failure in a window, then exit with an error code
        LOGGER.exception("MoM Narrator stopped with an error")
        show_message_box(WINDOW_TITLE, "MoM Narrator stopped with an error. Details are in:\n"
                         f"{settings_directory / LOG_FILE_NAME}", is_error=True)
        raise SystemExit(1)


def run_app(settings_directory: Path) -> None:
    enable_dpi_awareness()
    settings = load_settings(settings_directory)
    save_settings(settings, settings_directory)

    window = NarratorWindow(settings, settings_directory, on_settings_changed=lambda: save_settings(settings, settings_directory))
    logging.getLogger("mom_narrator.reader_controller").addHandler(window.log_handler)
    pipeline = ScreenReadingPipeline(settings)
    controller = ReaderController(
        pipeline.capture_segments, TextToSpeech(settings).synthesize_into, window.show_status,
        get_auto_narrator_voice=lambda: Voice.FEMALE if settings.auto_narrator_voice == Voice.FEMALE.value else Voice.MALE,
        get_volume=lambda: settings.volume_percent / 100,
    )
    window.on_preview_voice = controller.preview_voice
    hotkeys = settings.hotkeys
    hotkey_listener = HotkeyListener(
        {
            hotkeys.read_female: lambda: controller.request_reading(ReadingMode.FEMALE),
            hotkeys.read_male: lambda: controller.request_reading(ReadingMode.MALE),
            hotkeys.read_auto: lambda: controller.request_reading(ReadingMode.AUTO),
            hotkeys.pause: controller.toggle_pause,
            hotkeys.stop: controller.stop,
            hotkeys.read_fail: controller.read_fail_part,
            hotkeys.read_both_check_parts: controller.read_both_check_parts,
        },
        build_key_filter(settings, window),
    )
    hotkey_listener.start()
    window.show_status("Ready")
    LOGGER.info("Settings file: %s", settings_directory / "settings.json")

    def shut_down() -> None:
        hotkey_listener.stop()
        controller.shutdown()

    window.run(on_close=shut_down)
