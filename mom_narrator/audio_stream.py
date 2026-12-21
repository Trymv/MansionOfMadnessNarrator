"""Audio that is still arriving: one thread appends encoded bytes while another plays them."""
from __future__ import annotations

import threading
import time
from typing import Optional

MP3_FORMAT = "mp3"
WAV_FORMAT = "wav"
WAIT_POLL_SECONDS = 0.05


class GrowingAudio:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._data = bytearray()
        self._is_complete = False
        self.error: Optional[BaseException] = None
        self.file_format = MP3_FORMAT

    @property
    def is_complete(self) -> bool:
        with self._condition:
            return self._is_complete

    @property
    def byte_count(self) -> int:
        with self._condition:
            return len(self._data)

    def append(self, chunk: bytes) -> None:
        with self._condition:
            self._data.extend(chunk)
            self._condition.notify_all()

    def finish(self, error: Optional[BaseException] = None) -> None:
        with self._condition:
            if not self._is_complete:
                self.error = error
                self._is_complete = True
                self._condition.notify_all()

    def snapshot(self) -> bytes:
        with self._condition:
            return bytes(self._data)

    def wait_until_playable(self, minimum_bytes: int, stop_event: threading.Event, timeout_seconds: float) -> bool:
        """Waits for enough audio to start playing. Returns False if stopped, timed out or if no audio came."""
        deadline = time.monotonic() + timeout_seconds
        with self._condition:
            while (not (self._is_complete or len(self._data) >= minimum_bytes) and not stop_event.is_set()
                   and time.monotonic() < deadline):
                self._condition.wait(WAIT_POLL_SECONDS)
            has_enough_audio = self._is_complete or len(self._data) >= minimum_bytes
            return has_enough_audio and len(self._data) > 0 and not stop_event.is_set()

    def read(self, position: int, maximum_bytes: int, stop_event: threading.Event) -> bytes:
        """Bytes from position on, waiting for more to arrive. Empty when the audio has ended or stop is set."""
        with self._condition:
            while len(self._data) <= position and not self._is_complete and not stop_event.is_set():
                self._condition.wait(WAIT_POLL_SECONDS)
            if stop_event.is_set():
                return b""
            return bytes(self._data[position:position + maximum_bytes])
