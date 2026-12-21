"""Plays encoded audio (MP3 or WAV), even while it is still arriving, and can be stopped at any moment."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional, Tuple

import miniaudio
import numpy as np

from .audio_stream import MP3_FORMAT, GrowingAudio
from .silence_trimmer import EMPTY_SAMPLES, NO_TRIM, EdgeTrim, SilenceTrimmer

PLAYBACK_BUFFER_MILLISECONDS = 200
POLL_INTERVAL_SECONDS = 0.03
# Every sentence is converted to this format, so voices with other sample rates play the same way.
OUTPUT_SAMPLE_RATE = 24000
OUTPUT_CHANNEL_COUNT = 1
OUTPUT_SAMPLE_FORMAT = miniaudio.SampleFormat.SIGNED16
FULL_VOLUME = 1.0
# When no audio has been played for this long (the sound device or the arriving audio stalled), the
# sentence is given up, so reading never hangs.
STALLED_PLAYBACK_SECONDS = 8
LOGGER = logging.getLogger(__name__)


class _PlaybackProgress:
    def __init__(self) -> None:
        self.last_progress_time = time.monotonic()

    def mark(self) -> None:
        self.last_progress_time = time.monotonic()

    def is_stalled(self) -> bool:
        return time.monotonic() - self.last_progress_time > STALLED_PLAYBACK_SECONDS


class _GrowingAudioSource(miniaudio.StreamableSource):
    def __init__(self, audio: GrowingAudio, stop_event: threading.Event) -> None:
        self._audio = audio
        self._stop_event = stop_event
        self._position = 0

    def read(self, num_bytes: int) -> bytes:
        chunk = self._audio.read(self._position, num_bytes, self._stop_event)
        self._position += len(chunk)
        return chunk


def scale_to_volume(samples: np.ndarray, volume: float) -> np.ndarray:
    if volume >= FULL_VOLUME:
        return samples
    return (samples.astype(np.float32) * max(0.0, volume)).astype(np.int16)


def _forward_until_finished(decoded_stream, finished_event: threading.Event, stop_event: threading.Event,
                            get_volume: Callable[[], float], progress: _PlaybackProgress):
    """A miniaudio stream generator that passes on decoded samples at the current volume and marks when they
    run out. The volume is read for every buffer, so moving the slider changes a sentence that is playing."""
    required_frame_count = yield b""
    has_samples = True
    while has_samples and not stop_event.is_set():
        samples = _next_decoded_samples(decoded_stream, required_frame_count)
        has_samples = len(samples) > 0
        if has_samples:
            progress.mark()
            required_frame_count = yield scale_to_volume(samples, get_volume())
    finished_event.set()


def _next_decoded_samples(decoded_stream, frame_count: int) -> np.ndarray:
    try:
        return np.frombuffer(decoded_stream.send(frame_count), dtype=np.int16)
    except StopIteration:
        return EMPTY_SAMPLES


def _trim_silence(decoded_stream, trimmer: SilenceTrimmer, stop_event: threading.Event):
    """A decoded stream like miniaudio's, with silence trimmed. It never returns more frames than asked for,
    because the playback device refuses that."""
    frame_count = yield b""
    ready_samples = EMPTY_SAMPLES
    is_source_finished = False
    while (len(ready_samples) > 0 or not is_source_finished) and not stop_event.is_set():
        while len(ready_samples) < frame_count and not is_source_finished:
            samples = _next_decoded_samples(decoded_stream, frame_count)
            is_source_finished = len(samples) == 0
            new_samples = trimmer.finish() if is_source_finished else trimmer.feed(samples)
            ready_samples = np.concatenate([ready_samples, new_samples])
        samples_to_play, ready_samples = ready_samples[:frame_count], ready_samples[frame_count:]
        frame_count = yield samples_to_play


def _create_decoded_stream(audio: GrowingAudio,
                           stop_event: threading.Event) -> Tuple[object, Optional[_GrowingAudioSource]]:
    """Returns the decoded stream and the source it reads from, if any. The caller must hold on to the source
    until playback ends: miniaudio's stream_any holds it only through a reference cycle, which the garbage
    collector can free in the middle of a sentence and crash Python."""
    if audio.is_complete:
        return miniaudio.stream_memory(
            audio.snapshot(), output_format=OUTPUT_SAMPLE_FORMAT,
            nchannels=OUTPUT_CHANNEL_COUNT, sample_rate=OUTPUT_SAMPLE_RATE,
        ), None
    source_format = miniaudio.FileFormat.MP3 if audio.file_format == MP3_FORMAT else miniaudio.FileFormat.WAV
    growing_source = _GrowingAudioSource(audio, stop_event)
    return miniaudio.stream_any(
        growing_source, source_format=source_format, output_format=OUTPUT_SAMPLE_FORMAT,
        nchannels=OUTPUT_CHANNEL_COUNT, sample_rate=OUTPUT_SAMPLE_RATE,
    ), growing_source


def play_audio(audio: GrowingAudio, stop_event: threading.Event,
               leading: EdgeTrim = NO_TRIM, trailing: EdgeTrim = NO_TRIM,
               get_volume: Callable[[], float] = lambda: FULL_VOLUME) -> bool:
    """Blocks until the audio has played, stop_event is set or playback stalls. Returns True when it played to
    the end or was given up after a stall, False when stopped.

    leading and trailing shorten the silence at the start and end of the audio.
    """
    # Set on a stop or a stall. It also ends a wait for more audio inside the sound device's thread, which
    # must return before the device can close.
    playback_stop_event = threading.Event()
    finished_event = threading.Event()
    decoded_stream, growing_source = _create_decoded_stream(audio, playback_stop_event)
    trimmer = SilenceTrimmer(OUTPUT_SAMPLE_RATE, leading, trailing)
    if trimmer.is_trimming:
        decoded_stream = _trim_silence(decoded_stream, trimmer, playback_stop_event)
        next(decoded_stream)
    progress = _PlaybackProgress()
    stream = _forward_until_finished(decoded_stream, finished_event, playback_stop_event, get_volume, progress)
    next(stream)
    with miniaudio.PlaybackDevice(
        output_format=OUTPUT_SAMPLE_FORMAT,
        nchannels=OUTPUT_CHANNEL_COUNT,
        sample_rate=OUTPUT_SAMPLE_RATE,
        buffersize_msec=PLAYBACK_BUFFER_MILLISECONDS,
    ) as device:
        device.start(stream)
        _wait_for_playback(finished_event, stop_event, progress)
        is_stalled = progress.is_stalled() and not finished_event.is_set()
        if is_stalled:
            LOGGER.warning("Playback stalled for %d s; going on with the next sentence", STALLED_PLAYBACK_SECONDS)
        elif not stop_event.is_set():
            # The device still holds the last buffer of sound when the stream runs out.
            stop_event.wait(PLAYBACK_BUFFER_MILLISECONDS / 1000)
        playback_stop_event.set()
    # The device has closed, so nothing reads from the source any more.
    del growing_source
    return not stop_event.is_set()


def _wait_for_playback(finished_event: threading.Event, stop_event: threading.Event,
                       progress: _PlaybackProgress) -> None:
    while not finished_event.is_set() and not stop_event.is_set() and not progress.is_stalled():
        time.sleep(POLL_INTERVAL_SECONDS)
