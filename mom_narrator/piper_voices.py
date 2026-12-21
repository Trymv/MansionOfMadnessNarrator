"""The Piper voices offered in the window, where they are kept, and downloading them the first time.

Piper voices run on this computer, so they work offline and start speaking in about 0.1 s. Each voice is a
file of about 60 MB, downloaded from the Piper project's voice collection when it is first chosen.
Only voices whose licenses allow sharing are offered; see the Credits section of the README.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Set

from .speech_planner import Voice

LOGGER = logging.getLogger(__name__)

VOICE_COLLECTION_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
MODEL_SUFFIX = ".onnx"
# Piper needs this settings file next to each model.
CONFIG_SUFFIX = ".onnx.json"
PARTIAL_DOWNLOAD_SUFFIX = ".part"
DOWNLOAD_CHUNK_BYTES = 256 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 30
PROGRESS_STEP_PERCENT = 5


@dataclass(frozen=True)
class PiperVoiceInfo:
    model_name: str
    gender: Voice
    name: str
    accent: str
    # The middle of the pitches this voice reads sentences at (measured over 20 sentences from the game);
    # pitch_leveler moves each sentence toward it.
    usual_pitch_hz: float

    @property
    def description(self) -> str:
        return f"{self.name} ({self.accent})"


PIPER_VOICES = (
    PiperVoiceInfo("en_US-joe-medium", Voice.MALE, "Joe", "American", 93.0),
    PiperVoiceInfo("en_US-norman-medium", Voice.MALE, "Norman", "American", 105.5),
    PiperVoiceInfo("en_US-john-medium", Voice.MALE, "John", "American", 114.0),
    PiperVoiceInfo("en_GB-northern_english_male-medium", Voice.MALE, "Northern English man", "British", 108.5),
    PiperVoiceInfo("en_US-kristin-medium", Voice.FEMALE, "Kristin", "American", 153.5),
    PiperVoiceInfo("en_US-ljspeech-medium", Voice.FEMALE, "Linda", "American", 197.0),
    PiperVoiceInfo("en_GB-alba-medium", Voice.FEMALE, "Alba", "Scottish", 204.0),
    PiperVoiceInfo("en_GB-cori-medium", Voice.FEMALE, "Cori", "British", 204.0),
)


def piper_voices_for(gender: Voice):
    return [voice_info for voice_info in PIPER_VOICES if voice_info.gender == gender]


def usual_pitch_of(model_name: str) -> Optional[float]:
    voice_info = next((info for info in PIPER_VOICES if info.model_name == model_name), None)
    return voice_info.usual_pitch_hz if voice_info else None


def describe_piper_voice(model_name: str) -> str:
    voice_info = next((info for info in PIPER_VOICES if info.model_name == model_name), None)
    return voice_info.description if voice_info is not None else model_name


def get_piper_voice_directory() -> Path:
    """Next to the installed app but outside its folder, so updating the app keeps the voices."""
    if sys.platform == "win32":
        base_directory = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    else:
        base_directory = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))
    return base_directory / "mom-narrator" / "voices"


def voice_file_url(model_name: str, suffix: str) -> str:
    """"en_US-joe-medium" lives at en/en_US/joe/medium/ in the voice collection."""
    locale, speaker, quality = model_name.split("-")
    language = locale.split("_")[0]
    return f"{VOICE_COLLECTION_URL}/{language}/{locale}/{speaker}/{quality}/{model_name}{suffix}"


def model_path(voice_directory: Path, model_name: str) -> Path:
    return voice_directory / f"{model_name}{MODEL_SUFFIX}"


def is_voice_downloaded(voice_directory: Path, model_name: str) -> bool:
    config_path = voice_directory / f"{model_name}{CONFIG_SUFFIX}"
    return model_path(voice_directory, model_name).is_file() and config_path.is_file()


class VoiceDownloader:
    """Downloads Piper voices in the background, one thread per voice, and reports progress as status text."""

    def __init__(self, voice_directory: Path, on_status: Callable[[str], None],
                 open_url: Callable = urllib.request.urlopen) -> None:
        self._voice_directory = voice_directory
        self._on_status = on_status
        self._open_url = open_url
        self._lock = threading.Lock()
        self._downloading: Set[str] = set()

    @property
    def voice_directory(self) -> Path:
        return self._voice_directory

    def is_downloaded(self, model_name: str) -> bool:
        return is_voice_downloaded(self._voice_directory, model_name)

    def ensure_downloaded_in_background(self, model_name: str) -> Optional[threading.Thread]:
        """Starts downloading the voice unless it is already here or on its way. Returns the thread, if any."""
        with self._lock:
            if self.is_downloaded(model_name) or model_name in self._downloading:
                return None
            self._downloading.add(model_name)
        download_thread = threading.Thread(target=self._download_reporting_errors, args=(model_name,),
                                           name=f"download-{model_name}", daemon=True)
        download_thread.start()
        return download_thread

    def _download_reporting_errors(self, model_name: str) -> None:
        description = describe_piper_voice(model_name)
        try:
            self._voice_directory.mkdir(parents=True, exist_ok=True)
            self._download_file(model_name, CONFIG_SUFFIX)
            self._download_file(model_name, MODEL_SUFFIX, progress_description=description)
            LOGGER.info("Downloaded the Piper voice %s", model_name)
            self._on_status(f"Voice {description} is ready")
        except Exception as error:  # network, disk and HTTP errors all mean the same to the user
            LOGGER.warning("Could not download the Piper voice %s: %s", model_name, error)
            self._on_status(f"Could not download voice {description}; the online voice reads meanwhile")
        finally:
            with self._lock:
                self._downloading.discard(model_name)

    def _download_file(self, model_name: str, suffix: str, progress_description: str = "") -> None:
        """Downloads into a .part file and renames it when complete, so a broken download is never used.
        Progress is reported only when progress_description is given."""
        final_path = self._voice_directory / f"{model_name}{suffix}"
        partial_path = final_path.with_name(final_path.name + PARTIAL_DOWNLOAD_SUFFIX)
        try:
            with self._open_url(voice_file_url(model_name, suffix), timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
                total_bytes = int(response.headers.get("Content-Length") or 0)
                with open(partial_path, "wb") as partial_file:
                    self._copy_with_progress(response, partial_file, total_bytes, progress_description)
            os.replace(partial_path, final_path)
        finally:
            if partial_path.exists():
                partial_path.unlink()

    def _copy_with_progress(self, response, partial_file, total_bytes: int, description: str) -> None:
        copied_bytes = 0
        reported_percent = -PROGRESS_STEP_PERCENT
        chunk = response.read(DOWNLOAD_CHUNK_BYTES)
        while chunk:
            partial_file.write(chunk)
            copied_bytes += len(chunk)
            percent = copied_bytes * 100 // total_bytes if total_bytes else 0
            if description and total_bytes and percent >= reported_percent + PROGRESS_STEP_PERCENT:
                reported_percent = percent
                self._on_status(f"Downloading voice {description}... {percent}%")
            chunk = response.read(DOWNLOAD_CHUNK_BYTES)
