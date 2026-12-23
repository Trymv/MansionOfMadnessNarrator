"""Starts MoM Narrator: the window, the global hotkeys and the reading pipeline."""
from __future__ import annotations

import faulthandler
import logging
import sys
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np

from .active_window import ActiveWindow, get_active_window, is_game_window
from .auto_reader import AutoReader, NewTextDetector
from .gui import WINDOW_TITLE, NarratorWindow
from .hotkeys import HotkeyListener, describe_hotkey
from .icon_detector import load_icon_templates
from .paths import ICON_DIRECTORY
from .piper_voices import VoiceDownloader, get_piper_voice_directory
from .reader_controller import ReaderController
from .screen_capture import capture_screen
from .screen_text import ScreenText, ScreenTextReader
from .settings import (
    TTS_ENGINE_PIPER, HotkeySettings, Settings, get_settings_directory, load_settings, save_settings,
    voice_settings_signature,
)
from .single_instance import acquire_single_instance_lock
from .speech_planner import ReadingMode, SpeechOptions, SpeechSegment, Voice, plan_buttons, plan_speech
from .tts_engines import PiperTextToSpeech, PiperVoiceNotReadyError, TextToSpeech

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


# Without its own ID, Windows groups the app under pythonw.exe and shows Python's icon in the taskbar.
WINDOWS_APP_ID = "MoMNarrator.App"


def use_own_taskbar_icon() -> None:
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    except (AttributeError, OSError):
        LOGGER.info("Could not set the taskbar icon ID")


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

    def __init__(self, settings: Settings, detector: NewTextDetector) -> None:
        self._settings = settings
        self._detector = detector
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

    def _capture_screen_text(self) -> ScreenText:
        """For a key press: whatever is on screen."""
        active_window = get_active_window()
        game_window = active_window if is_game_window(active_window, self._settings.game_window_title) else None
        screen_text = self.recognize_screen_text(capture_screen(game_window, self._settings.monitor_index))
        LOGGER.info("Found text: %s | buttons: %s", screen_text.main_text, screen_text.button_labels)
        return screen_text

    def capture_segments(self) -> List[SpeechSegment]:
        """The text on screen. Tells auto read that this text was read."""
        screen_text = self._capture_screen_text()
        self._detector.mark_as_read(screen_text.main_text)
        return self.plan_segments(screen_text)

    def capture_button_segments(self) -> List[SpeechSegment]:
        return plan_buttons(self._capture_screen_text().button_labels, self._settings.button_pause_seconds)

    def capture_game_image(self) -> Optional[np.ndarray]:
        """For auto read: a screenshot only while the game is in front, so other programs are never read.
        Where the window in front cannot be found out (None), the screen is read anyway."""
        if not self._reader_ready.is_set():
            return None
        active_window = get_active_window()
        if active_window is not None and not is_game_window(active_window, self._settings.game_window_title):
            return None
        return capture_screen(active_window, self._settings.monitor_index)

    def recognize_screen_text(self, image: np.ndarray) -> ScreenText:
        self._reader_ready.wait()
        return self._screen_text_reader.read_screen_text(image)

    def plan_segments(self, screen_text: ScreenText) -> List[SpeechSegment]:
        return plan_speech(screen_text, SpeechOptions(
            should_read_placement=self._settings.read_placement,
            sentence_pause_seconds=self._settings.sentence_pause_seconds,
            should_stop_on_checks=self._settings.stop_on_pass_fail_checks,
        ))


def build_key_filter(settings: Settings, window: NarratorWindow):
    def should_handle_keys() -> bool:
        # While a new key is being chosen or a search is typed in the window, a letter must not also read.
        if window.is_typing_or_choosing_key:
            return False
        if not settings.only_when_game_focused:
            return True
        active_window = get_active_window()
        if active_window is None:
            return True
        is_narrator_window = active_window.is_own_window or active_window.title == WINDOW_TITLE
        is_allowed = is_narrator_window or is_game_window(active_window, settings.game_window_title)
        if not is_allowed:
            window.show_status(f"Key ignored: \"{active_window.title}\" is not the game window")
        return is_allowed

    return should_handle_keys


def build_auto_read_focus_check(settings: Settings, show_status: Callable[[str], None],
                                get_window: Callable[[], Optional[ActiveWindow]] = get_active_window):
    """With "only while the game is focused" on, auto read only looks at the screen while the game is the window in
    front. Unlike for the keys, the narrator's own window does not count: when the game window is not found the
    whole screen is read, and that would include this app's list of what was read."""
    was_game_in_front = True

    def is_game_in_front() -> bool:
        nonlocal was_game_in_front
        if not settings.only_when_game_focused:
            return True
        active_window = get_window()
        # Without a way to see the active window (Linux without xdotool), auto read works as before.
        is_in_front = active_window is None or is_game_window(active_window, settings.game_window_title)
        if is_in_front != was_game_in_front:
            show_status("Auto read is back on" if is_in_front else "Auto read paused: the game is not the window in front")
        was_game_in_front = is_in_front
        return is_in_front

    return is_game_in_front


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


def build_hotkey_actions(hotkeys: HotkeySettings, controller: ReaderController) -> Dict[str, Callable[[], None]]:
    return {
        hotkeys.read_female: lambda: controller.request_reading(ReadingMode.FEMALE),
        hotkeys.read_male: lambda: controller.request_reading(ReadingMode.MALE),
        hotkeys.read_auto: lambda: controller.request_reading(ReadingMode.AUTO),
        hotkeys.read_buttons: controller.read_buttons,
        hotkeys.pause: controller.toggle_pause,
        hotkeys.stop: controller.stop,
        hotkeys.read_fail: controller.read_fail_part,
        hotkeys.read_both_check_parts: controller.read_both_check_parts,
    }


def describe_check_keys(hotkeys: HotkeySettings) -> str:
    """Shown while reading waits at a pass/fail check."""
    return (f"{describe_hotkey(hotkeys.read_auto)} = pass, {describe_hotkey(hotkeys.read_fail)} = fail, "
            f"{describe_hotkey(hotkeys.stop)} = stop")


def _load_chosen_piper_voices(piper_engine: PiperTextToSpeech) -> None:
    for voice in (Voice.MALE, Voice.FEMALE):
        try:
            piper_engine.load_voice(piper_engine.chosen_voice_id(voice))
        except PiperVoiceNotReadyError:
            LOGGER.info("A Piper voice is downloading; it is used once it is ready")
        except Exception:  # a broken voice file must not stop the app; reading falls back to another voice
            LOGGER.exception("Could not load a Piper voice")


def prepare_piper_voices(settings: Settings, piper_engine: PiperTextToSpeech) -> None:
    """When Piper is chosen, downloads the chosen voices if needed and loads them in the background, so the
    first sentence does not wait the second it takes to load a voice."""
    if settings.tts_engine == TTS_ENGINE_PIPER:
        threading.Thread(target=_load_chosen_piper_voices, args=(piper_engine,), name="piper-load",
                         daemon=True).start()


def ask_for_mac_permissions(window: NarratorWindow) -> None:
    if sys.platform != "darwin":
        return
    from .mac_permissions import describe_missing_permissions, request_missing_permissions

    missing_permissions = request_missing_permissions()
    if missing_permissions:
        window.show_notice("Permissions needed", describe_missing_permissions(missing_permissions))


def run_app(settings_directory: Path) -> None:
    enable_dpi_awareness()
    use_own_taskbar_icon()
    settings = load_settings(settings_directory)
    save_settings(settings, settings_directory)

    window = NarratorWindow(settings, settings_directory, on_settings_changed=lambda: save_settings(settings, settings_directory))
    logging.getLogger("mom_narrator.reader_controller").addHandler(window.log_handler)
    new_text_detector = NewTextDetector()
    pipeline = ScreenReadingPipeline(settings, new_text_detector)
    piper_engine = PiperTextToSpeech(settings, VoiceDownloader(get_piper_voice_directory(), window.show_status))
    controller = ReaderController(
        pipeline.capture_segments, TextToSpeech(settings, piper_engine).synthesize_into, window.show_status,
        get_auto_narrator_voice=lambda: Voice.FEMALE if settings.auto_narrator_voice == Voice.FEMALE.value else Voice.MALE,
        get_volume=lambda: settings.volume_percent / 100,
        get_voice_settings=lambda: voice_settings_signature(settings),
        capture_button_segments=pipeline.capture_button_segments,
        describe_check_keys=lambda: describe_check_keys(settings.hotkeys),
    )
    window.on_preview_voice = controller.preview_voice
    window.on_piper_voices_needed = lambda: prepare_piper_voices(settings, piper_engine)
    hotkey_listener = HotkeyListener(build_hotkey_actions(settings.hotkeys, controller),
                                     build_key_filter(settings, window))
    window.on_hotkeys_changed = lambda: hotkey_listener.set_actions(build_hotkey_actions(settings.hotkeys, controller))
    hotkey_listener.start()
    is_game_in_front = build_auto_read_focus_check(settings, window.show_status)
    auto_reader = AutoReader(
        is_enabled=lambda: settings.auto_read_new_text and is_game_in_front(), is_reader_busy=lambda: controller.is_busy,
        capture_game_image=pipeline.capture_game_image, recognize_screen_text=pipeline.recognize_screen_text,
        plan_segments=pipeline.plan_segments, read_new_text=controller.read_new_text, detector=new_text_detector,
        prepare_new_text=controller.prepare_audio, get_check_seconds=lambda: settings.auto_read_check_seconds,
    )
    auto_reader.start()
    window.show_status("Ready")
    ask_for_mac_permissions(window)
    prepare_piper_voices(settings, piper_engine)
    LOGGER.info("Settings file: %s", settings_directory / "settings.json")

    def shut_down() -> None:
        hotkey_listener.stop()
        auto_reader.stop()
        controller.shutdown()

    window.run(on_close=shut_down)
