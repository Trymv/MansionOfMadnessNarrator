"""Auto read: watches the game screen and reads new dialog text without a key press.

The screen is checked every CHECK_INTERVAL_SECONDS while nothing is being read. A text is read once it is
new and has looked the same on two checks in a row, so text that is still appearing is not read half-drawn.
"""
from __future__ import annotations

import difflib
import logging
import re
import threading
from typing import Callable, List, Optional

import cv2
import numpy as np

from .screen_text import ScreenText
from .speech_planner import SpeechSegment

LOGGER = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 0.75
# OCR of the same dialog differs by a few characters between screenshots.
SAME_TEXT_MINIMUM_SIMILARITY = 0.9
# One screenshot without text can be a fade between dialogs, so a dialog only counts as closed after two.
EMPTY_CHECKS_BEFORE_DIALOG_COUNTS_AS_CLOSED = 2
# Without a dialog, the most text on screen is a monster's name or a lone label, such as "Cultist".
MINIMUM_DIALOG_WORD_COUNT = 4
THUMBNAIL_SIZE = (160, 90)
# Average grey-level change (0-255) of the thumbnail below which the screen counts as unchanged, so the
# last recognised text is reused instead of running OCR again. Small animations on the board stay below it.
UNCHANGED_SCREEN_MAXIMUM_DIFFERENCE = 1.5
# A small dialog can change the screen less than that, so the text is recognised again after this many
# checks (3 seconds) even when the screen looks unchanged.
MAXIMUM_CHECKS_WITHOUT_RECOGNITION = 4
WORD_PATTERN = re.compile(r"[a-z0-9]+")
# A line anywhere on screen that is exactly one of these marks a game menu, confirmation or the message log,
# which auto read leaves alone. The keys still read them. "Confirm" is not one: story puzzles have it too.
MENU_MARKER_LINES = {
    "message log", "current objective", "resume scenario", "save and quit", "end game",
    "set fire", "investigator eliminated", "options", "graphics settings", "new game", "my collection",
    "collection", "quit", "select scenario", "select investigators", "return to main menu",
    "gain starting items", "difficulty", "duration",
}
# The start of a dialog text that is a menu question rather than story.
MENU_TEXT_STARTS = (
    "what type of weapon will you attack with", "save progress and quit game", "are you sure you want",
    "resume saved game", "mansions of madness", "end the investigator phase", "return to scenario selection",
    "investigators begin the scenario with the following",
)


def normalize_text(text: str) -> str:
    return " ".join(WORD_PATTERN.findall(text.lower()))


def is_same_text(first_text: str, second_text: str) -> bool:
    if not first_text or not second_text:
        return False
    return difflib.SequenceMatcher(None, first_text, second_text).ratio() >= SAME_TEXT_MINIMUM_SIMILARITY


def is_game_menu(screen_text: ScreenText) -> bool:
    normalized_lines = {normalize_text(line) for line in screen_text.all_lines + screen_text.button_labels}
    has_menu_marker_line = not normalized_lines.isdisjoint(MENU_MARKER_LINES)
    is_menu_text = normalize_text(screen_text.main_text).startswith(MENU_TEXT_STARTS)
    return has_menu_marker_line or is_menu_text or screen_text.is_story_page


class NewTextDetector:
    """Decides when a dialog text is new and settled. Thread-safe: key presses also mark texts as read."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_read_text = ""
        self._candidate_text = ""
        self._empty_check_count = 0

    def mark_as_read(self, text: str) -> None:
        with self._lock:
            self._last_read_text = normalize_text(text)
            self._candidate_text = ""

    def is_new_settled_text(self, text: str) -> bool:
        normalized_text = normalize_text(text)
        with self._lock:
            if len(normalized_text.split()) < MINIMUM_DIALOG_WORD_COUNT:
                self._note_no_dialog()
                return False
            self._empty_check_count = 0
            return self._note_dialog(normalized_text)

    def _note_no_dialog(self) -> None:
        self._candidate_text = ""
        self._empty_check_count += 1
        if self._empty_check_count >= EMPTY_CHECKS_BEFORE_DIALOG_COUNTS_AS_CLOSED:
            # The dialog closed, so the same text showing up again later is read again.
            self._last_read_text = ""

    def _note_dialog(self, normalized_text: str) -> bool:
        if is_same_text(normalized_text, self._last_read_text):
            self._candidate_text = ""
            return False
        if is_same_text(normalized_text, self._candidate_text):
            self._candidate_text = ""
            self._last_read_text = normalized_text
            return True
        self._candidate_text = normalized_text
        return False


def make_thumbnail(image_bgr: np.ndarray) -> np.ndarray:
    grayscale_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(grayscale_image, THUMBNAIL_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)


class AutoReader:
    def __init__(self, is_enabled: Callable[[], bool], is_reader_busy: Callable[[], bool],
                 capture_game_image: Callable[[], Optional[np.ndarray]],
                 recognize_screen_text: Callable[[np.ndarray], ScreenText],
                 plan_segments: Callable[[ScreenText], List[SpeechSegment]],
                 read_new_text: Callable[[List[SpeechSegment]], None], detector: NewTextDetector) -> None:
        self._is_enabled = is_enabled
        self._is_reader_busy = is_reader_busy
        self._capture_game_image = capture_game_image
        self._recognize_screen_text = recognize_screen_text
        self._plan_segments = plan_segments
        self._read_new_text = read_new_text
        self._detector = detector
        self._last_thumbnail: Optional[np.ndarray] = None
        self._last_screen_text = ScreenText()
        self._checks_since_recognition = 0
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._watch_screen, name="auto-read", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _watch_screen(self) -> None:
        while not self._stop_event.wait(CHECK_INTERVAL_SECONDS):
            self._check_screen_logging_errors()

    def _check_screen_logging_errors(self) -> None:
        try:
            self.check_screen()
        except Exception:  # an error must not end the watcher thread for the rest of the session
            LOGGER.exception("Auto read could not check the screen")

    def check_screen(self) -> None:
        if not self._is_enabled() or self._is_reader_busy():
            return
        image = self._capture_game_image()
        if image is None:
            return
        screen_text = self._recognize_if_screen_changed(image)
        # A menu is skipped without telling the detector, so the dialog under it is not read again afterwards.
        if is_game_menu(screen_text):
            return
        if self._detector.is_new_settled_text(screen_text.main_text):
            LOGGER.info("Auto read found new text: %s | buttons: %s", screen_text.main_text, screen_text.button_labels)
            self._read_new_text(self._plan_segments(screen_text))

    def _recognize_if_screen_changed(self, image: np.ndarray) -> ScreenText:
        thumbnail = make_thumbnail(image)
        self._checks_since_recognition += 1
        is_unchanged = (
            self._last_thumbnail is not None
            and float(np.mean(np.abs(thumbnail - self._last_thumbnail))) < UNCHANGED_SCREEN_MAXIMUM_DIFFERENCE
        )
        if not is_unchanged or self._checks_since_recognition >= MAXIMUM_CHECKS_WITHOUT_RECOGNITION:
            self._last_screen_text = self._recognize_screen_text(image)
            self._last_thumbnail = thumbnail
            self._checks_since_recognition = 0
        return self._last_screen_text
