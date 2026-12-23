"""The reading state machine behind the hotkeys: read, pause, resume with another voice, stop.

States:
    IDLE      -> a read key captures the screen and starts reading.
    CAPTURING -> the screen is being recognised; read keys are ignored, stop cancels.
    READING   -> read keys are ignored; pause pauses; stop stops.
    PAUSED    -> pause resumes in the same voice; a read key resumes in that key's voice; stop stops.
    AWAITING_CHECK -> reading reached a pass/fail check: the auto-read key (R) reads the pass part,
                 the fail key (F) reads the fail part, stop stops. Both use the voice reading started with.
The buttons key (T) reads the buttons on screen from IDLE, or from AWAITING_CHECK, which it then returns to.
Pausing in the middle of a sentence restarts that sentence when reading resumes.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from concurrent.futures import Future, ThreadPoolExecutor
from enum import Enum
from typing import Callable, Dict, Hashable, Iterable, List, Optional, Set, Tuple

from .audio_player import play_audio
from .audio_stream import GrowingAudio
from .silence_trimmer import NO_TRIM, TRIM_ALL_SECONDS, EdgeTrim
from .speech_planner import CheckPart, ReadingMode, Speaker, SpeechSegment, Voice, resolve_voice

LOGGER = logging.getLogger(__name__)

# About a third of a second of online (48 kbit/s MP3) audio: enough to play without stutter.
MINIMUM_BYTES_BEFORE_PLAYING = 2000
# Longer than the online voice's own time limit, so the offline voice it falls back to has time to answer.
AUDIO_WAIT_TIMEOUT_SECONDS = 30
# Most of the silence between two online-voice sentences is at the end of the first one.
TRAILING_SHARE_OF_PAUSE_TRIM = 0.75
# Clauses after commas can be short, so several upcoming ones are prepared while one plays.
PREFETCH_SEGMENT_COUNT = 3


# The text, the voice, and the voice settings it was made with: audio made before a voice or speed change
# (such as the Preview sentence) is not played again after it.
AudioKey = Tuple[str, Voice, Hashable]


class ReaderState(Enum):
    IDLE = "Idle"
    CAPTURING = "Reading the screen..."
    READING = "Reading"
    PAUSED = "Paused"
    AWAITING_CHECK = "Pass/fail check"


@dataclass
class _WaitingCheck:
    """A pass/fail check that waits for its outcome while the buttons are read."""
    segments: List[SpeechSegment]
    end_index: int
    mode: ReadingMode


def _first_index_of_part(segments: List[SpeechSegment], part: CheckPart, start_index: int = 0) -> int:
    """The index of the first segment of this check part, or len(segments) if there is none."""
    return next((index for index in range(start_index, len(segments)) if segments[index].check_part == part),
                len(segments))


def _gap_trim(segment_after_gap: Optional[SpeechSegment], share: float) -> EdgeTrim:
    """How much of one side of the gap before segment_after_gap to trim; share says which side's part."""
    if segment_after_gap is None:
        return NO_TRIM
    if segment_after_gap.shorten_gap_to_seconds is not None:
        return EdgeTrim(TRIM_ALL_SECONDS, keep_seconds=segment_after_gap.shorten_gap_to_seconds * share)
    if segment_after_gap.pause_before_seconds < 0:
        return EdgeTrim(-segment_after_gap.pause_before_seconds * share)
    return NO_TRIM


class ReaderController:
    def __init__(self, capture_segments: Callable[[], List[SpeechSegment]],
                 synthesize: Callable[[str, Voice, GrowingAudio], None],
                 on_status_changed: Callable[[str], None],
                 get_auto_narrator_voice: Callable[[], Voice] = lambda: Voice.MALE,
                 get_volume: Callable[[], float] = lambda: 1.0,
                 get_voice_settings: Callable[[], Hashable] = lambda: None,
                 capture_button_segments: Callable[[], List[SpeechSegment]] = lambda: [],
                 describe_check_keys: Callable[[], str] = lambda: "") -> None:
        self._get_auto_narrator_voice = get_auto_narrator_voice
        self._get_voice_settings = get_voice_settings
        self._get_volume = get_volume
        self._capture_segments = capture_segments
        self._capture_button_segments = capture_button_segments
        self._describe_check_keys = describe_check_keys
        self._waiting_check: Optional[_WaitingCheck] = None
        self._synthesize = synthesize
        self._on_status_changed = on_status_changed
        self._lock = threading.RLock()
        self._state = ReaderState.IDLE
        self._mode = ReadingMode.AUTO
        self._segments: List[SpeechSegment] = []
        self._segment_index = 0
        # Reading stops before this index: at a pass/fail check, or at the end of the chosen part.
        self._end_index = 0
        self._check_part_being_read = CheckPart.NONE
        # Each capture or playback run gets a new generation; results from older ones are ignored.
        self._generation = 0
        self._stop_event = threading.Event()
        self._capture_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capture")
        self._speech_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech")
        self._audio_cache: Dict[AudioKey, GrowingAudio] = {}
        self._synthesis_futures: Dict[AudioKey, Future] = {}
        # Audio started by prepare_audio for text that auto read has seen once but not yet read.
        self._prepared_keys: Set[AudioKey] = set()

    @property
    def state(self) -> ReaderState:
        return self._state

    @property
    def is_busy(self) -> bool:
        """Reading, paused or recognising the screen. Waiting at a pass/fail check does not count."""
        return self._state in (ReaderState.CAPTURING, ReaderState.READING, ReaderState.PAUSED)

    def read_new_text(self, segments: List[SpeechSegment]) -> None:
        """Auto read found new text: reads it in the R key's mode. A new dialog replaces a check that was
        never answered, because the game has moved on."""
        with self._lock:
            if self.is_busy or not segments:
                return
            self._stop_event.set()
            self._load_segments(segments)
            self._start_playback(ReadingMode.AUTO)

    def prepare_audio(self, segments: List[SpeechSegment]) -> None:
        """Auto read saw new text that may still be appearing: starts making its first sentences now, so
        reading starts at once if the text turns out to be finished. Audio prepared for an earlier text
        that was never read is dropped, so it does not hold up the voice."""
        with self._lock:
            if self.is_busy:
                return
            segments_to_prepare = segments[:PREFETCH_SEGMENT_COUNT]
            new_keys = {self._audio_key(segment, ReadingMode.AUTO) for segment in segments_to_prepare}
            self._drop_audio(self._prepared_keys - new_keys)
            for segment in segments_to_prepare:
                self._request_audio(segment, ReadingMode.AUTO)
            self._prepared_keys = new_keys

    def request_reading(self, mode: ReadingMode) -> None:
        with self._lock:
            if self._state == ReaderState.IDLE:
                self._start_capture(mode, self._capture_segments)
            elif self._state == ReaderState.PAUSED:
                self._start_playback(mode)
            elif self._state == ReaderState.AWAITING_CHECK and mode == ReadingMode.AUTO:
                self._start_check_part(CheckPart.PASS)

    def read_buttons(self) -> None:
        """Reads the buttons on screen. A pass/fail check that waits for its outcome still waits afterwards."""
        with self._lock:
            if self._state == ReaderState.AWAITING_CHECK:
                self._waiting_check = _WaitingCheck(self._segments, self._end_index, self._mode)
            elif self._state != ReaderState.IDLE:
                return
            self._start_capture(ReadingMode.AUTO, self._capture_button_segments)

    def read_fail_part(self) -> None:
        with self._lock:
            if self._state == ReaderState.AWAITING_CHECK:
                self._start_check_part(CheckPart.FAIL)

    def read_both_check_parts(self) -> None:
        """For when one player passes and another fails the same check."""
        with self._lock:
            if self._state == ReaderState.AWAITING_CHECK:
                self._start_check_part(CheckPart.PASS, should_read_other_part=True)

    def _start_check_part(self, part: CheckPart, should_read_other_part: bool = False) -> None:
        """Reads the chosen part (the pass part comes before the fail part), then what comes after the whole
        check, such as "Then flip the Spell ..."."""
        start_index = _first_index_of_part(self._segments, part)
        if start_index >= len(self._segments):
            self._clear_segments()
            self._set_state(ReaderState.IDLE, f"no {part.value} part found")
            return
        if not should_read_other_part:
            other_part = CheckPart.FAIL if part == CheckPart.PASS else CheckPart.PASS
            self._segments = [segment for segment in self._segments if segment.check_part != other_part]
        self._end_index = len(self._segments)
        self._segment_index = _first_index_of_part(self._segments, part)
        self._check_part_being_read = part
        self._start_playback(self._mode)

    def _prefetch_check_parts(self) -> None:
        """Starts making both outcomes' first sentence while the player decides, so either starts at once."""
        for part in (CheckPart.PASS, CheckPart.FAIL):
            first_index = _first_index_of_part(self._segments, part)
            if first_index < len(self._segments):
                self._request_audio(self._segments[first_index], self._mode)

    def toggle_pause(self) -> None:
        with self._lock:
            if self._state == ReaderState.READING:
                self._stop_event.set()
                self._generation += 1
                self._set_state(ReaderState.PAUSED)
            elif self._state == ReaderState.PAUSED:
                self._start_playback(self._mode)

    def stop(self) -> None:
        with self._lock:
            self._stop_event.set()
            self._generation += 1
            self._clear_segments()
            self._set_state(ReaderState.IDLE)

    def _clear_segments(self) -> None:
        self._segments = []
        self._segment_index = 0
        self._end_index = 0
        self._check_part_being_read = CheckPart.NONE
        self._waiting_check = None

    def _load_segments(self, segments: List[SpeechSegment]) -> None:
        """Reading stops at the first pass/fail check, if there is one. Audio already made or being made for
        these sentences, such as audio auto read prepared, is kept."""
        new_texts = {segment.text for segment in segments}
        self._drop_audio([key for key in self._audio_cache if key[0] not in new_texts])
        self._prepared_keys = set()
        self._segments = segments
        self._segment_index = 0
        self._check_part_being_read = CheckPart.NONE
        self._end_index = next(
            (index for index, segment in enumerate(segments) if segment.check_part != CheckPart.NONE), len(segments)
        )

    def shutdown(self) -> None:
        self.stop()
        self._capture_executor.shutdown(wait=False)
        self._speech_executor.shutdown(wait=False)

    def _set_state(self, state: ReaderState, detail: str = "") -> None:
        self._state = state
        self._on_status_changed(state.value + (f": {detail}" if detail else ""))

    def _start_capture(self, mode: ReadingMode, capture_segments: Callable[[], List[SpeechSegment]]) -> None:
        self._generation += 1
        self._mode = mode
        self._set_state(ReaderState.CAPTURING)
        self._capture_executor.submit(self._capture_and_start_reading, self._generation, capture_segments)

    def _capture_and_start_reading(self, generation: int,
                                   capture_segments: Callable[[], List[SpeechSegment]]) -> None:
        try:
            segments = capture_segments()
        except Exception:  # keep the app alive whatever OCR or screen capture throws
            LOGGER.exception("Reading the screen failed")
            segments = []
        with self._lock:
            if generation != self._generation:
                return
            self._load_segments(segments)
            if segments:
                self._start_playback(self._mode)
            elif self._waiting_check is not None:
                self._return_to_waiting_check()
            else:
                self._set_state(ReaderState.IDLE, "nothing found to read")

    def _start_playback(self, mode: ReadingMode) -> None:
        self._generation += 1
        self._mode = mode
        self._stop_event = threading.Event()
        self._set_state(ReaderState.READING, mode.value + " voice")
        threading.Thread(
            target=self._play_segments, args=(self._generation, self._stop_event, mode),
            name="playback", daemon=True,
        ).start()

    def _synthesize_logging_errors(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        try:
            self._synthesize(text, voice, audio)
        except Exception:  # a sentence that cannot be synthesised is skipped instead of stopping everything
            LOGGER.exception("Could not synthesise: %s", text)
        finally:
            audio.finish()

    def _resolve_voice(self, segment: SpeechSegment, mode: ReadingMode) -> Voice:
        return resolve_voice(segment, mode, self._get_auto_narrator_voice())

    def _audio_key(self, segment: SpeechSegment, mode: ReadingMode) -> AudioKey:
        return segment.text, self._resolve_voice(segment, mode), self._get_voice_settings()

    def _request_audio(self, segment: SpeechSegment, mode: ReadingMode) -> GrowingAudio:
        cache_key = self._audio_key(segment, mode)
        with self._lock:
            if cache_key not in self._audio_cache:
                audio = GrowingAudio()
                self._audio_cache[cache_key] = audio
                self._synthesis_futures[cache_key] = self._speech_executor.submit(
                    self._synthesize_logging_errors, cache_key[0], cache_key[1], audio)
            return self._audio_cache[cache_key]

    def _drop_audio(self, keys: Iterable[AudioKey]) -> None:
        """Forgets this audio; synthesis that has not started yet is cancelled."""
        for key in list(keys):
            self._audio_cache.pop(key, None)
            future = self._synthesis_futures.pop(key, None)
            if future is not None:
                future.cancel()

    def preview_voice(self, voice: Voice, sample_text: str) -> None:
        """Speaks a sample with the current voice settings. Only when nothing else is being read."""
        with self._lock:
            if self._state != ReaderState.IDLE:
                return
            self._load_segments([SpeechSegment(sample_text, Speaker.NARRATOR)])
            self._start_playback(ReadingMode.FEMALE if voice == Voice.FEMALE else ReadingMode.MALE)

    def _prefetch_segments(self, first_index: int, mode: ReadingMode) -> None:
        for index in range(first_index, first_index + PREFETCH_SEGMENT_COUNT):
            upcoming_segment = self._get_next_segment(index)
            if upcoming_segment is not None:
                self._request_audio(upcoming_segment, mode)

    def _get_next_segment(self, next_index: int) -> Optional[SpeechSegment]:
        with self._lock:
            return self._segments[next_index] if next_index < self._end_index else None

    def _get_segment_to_play(self, generation: int) -> Optional[Tuple[int, SpeechSegment]]:
        with self._lock:
            is_current_run = generation == self._generation
            if not is_current_run or self._segment_index >= self._end_index:
                return None
            return self._segment_index, self._segments[self._segment_index]

    def _play_one_segment(self, audio: GrowingAudio, segment: SpeechSegment,
                          next_segment: Optional[SpeechSegment], stop_event: threading.Event) -> bool:
        """Returns True when the segment was spoken (or skipped after an error), False when interrupted."""
        if segment.pause_before_seconds > 0 and stop_event.wait(segment.pause_before_seconds):
            return False
        is_playable = audio.wait_until_playable(MINIMUM_BYTES_BEFORE_PLAYING, stop_event, AUDIO_WAIT_TIMEOUT_SECONDS)
        if stop_event.is_set():
            return False
        if not is_playable:
            LOGGER.warning("Skipped a sentence without audio (none came within %d s): %s",
                           AUDIO_WAIT_TIMEOUT_SECONDS, segment.text)
            return True
        # A shortened gap is trimmed on both sides: the end of one sentence and the start of the next.
        return play_audio(
            audio, stop_event,
            leading=_gap_trim(segment, 1 - TRAILING_SHARE_OF_PAUSE_TRIM),
            trailing=_gap_trim(next_segment, TRAILING_SHARE_OF_PAUSE_TRIM),
            get_volume=self._get_volume,
        )

    def _advance_segment_index(self, generation: int) -> None:
        with self._lock:
            if generation == self._generation:
                self._segment_index += 1

    def _play_segments(self, generation: int, stop_event: threading.Event, mode: ReadingMode) -> None:
        is_interrupted = False
        current = self._get_segment_to_play(generation)
        while current is not None and not is_interrupted:
            index, segment = current
            # Request this sentence before prefetching the next ones: synthesis runs in request order.
            audio = self._request_audio(segment, mode)
            next_segment = self._get_next_segment(index + 1)
            self._prefetch_segments(index + 1, mode)
            LOGGER.info("Speaking [%s]: %s", self._resolve_voice(segment, mode).value, segment.text)
            is_interrupted = not self._play_one_segment(audio, segment, next_segment, stop_event) or stop_event.is_set()
            if not is_interrupted:
                self._advance_segment_index(generation)
                current = self._get_segment_to_play(generation)
        with self._lock:
            if generation == self._generation and not is_interrupted:
                self._finish_run()

    def _finish_run(self) -> None:
        is_stopped_at_check = (self._check_part_being_read == CheckPart.NONE
                               and self._end_index < len(self._segments))
        if is_stopped_at_check:
            self._wait_at_check()
        elif self._waiting_check is not None:
            self._return_to_waiting_check()
        else:
            self._clear_segments()
            self._set_state(ReaderState.IDLE, "finished")

    def _wait_at_check(self) -> None:
        self._prefetch_check_parts()
        self._set_state(ReaderState.AWAITING_CHECK, self._describe_check_keys())

    def _return_to_waiting_check(self) -> None:
        check = self._waiting_check
        self._load_segments(check.segments)
        self._segment_index = check.end_index
        self._mode = check.mode
        self._waiting_check = None
        self._wait_at_check()
