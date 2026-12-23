"""The Piper voices offered in the window, where they are kept, and downloading them the first time.

Piper voices run on this computer, so they work offline and start speaking in about 0.1 s. Each voice is a
file of 60-75 MB, downloaded from the Piper project's voice collection when it is first chosen. Some files
hold many readers; a voice from one of them is saved as "file#reader", such as "en_GB-vctk-medium#p254".
Only voices whose licenses allow sharing are offered; see the Credits section of the README.
"""
from __future__ import annotations

import logging
import os
import ssl
import sys
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Set, Tuple

from .speech_planner import Voice
from .user_folders import get_data_folder

LOGGER = logging.getLogger(__name__)

VOICE_COLLECTION_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
MODEL_SUFFIX = ".onnx"
# Piper needs this settings file next to each model.
CONFIG_SUFFIX = ".onnx.json"
PARTIAL_DOWNLOAD_SUFFIX = ".part"
DOWNLOAD_CHUNK_BYTES = 256 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 30
PROGRESS_STEP_PERCENT = 5
SPEAKER_SEPARATOR = "#"


def split_voice_id(voice_id: str) -> Tuple[str, Optional[str]]:
    """The model file name, and the reader within it for a file that holds many readers."""
    model_name, _, speaker = voice_id.partition(SPEAKER_SEPARATOR)
    return model_name, speaker or None


@dataclass(frozen=True)
class PiperVoiceInfo:
    voice_id: str
    gender: Voice
    name: str
    accent: str

    @property
    def model_name(self) -> str:
        return split_voice_id(self.voice_id)[0]

    @property
    def description(self) -> str:
        return f"{self.name} ({self.accent})"


PIPER_VOICES = (
    PiperVoiceInfo("en_US-joe-medium", Voice.MALE, "Joe", "American"),
    PiperVoiceInfo("en_US-norman-medium", Voice.MALE, "Norman", "American"),
    PiperVoiceInfo("en_US-john-medium", Voice.MALE, "John", "American"),
    PiperVoiceInfo("en_GB-northern_english_male-medium", Voice.MALE, "Northern English man", "British"),
    # The deep voices are readers from multi-speaker sets, which also keep a steadier pitch between sentences.
    PiperVoiceInfo("en_GB-vctk-medium#p254", Voice.MALE, "Deep man p254", "British"),
    PiperVoiceInfo("en_GB-vctk-medium#p237", Voice.MALE, "Deep man p237", "British"),
    PiperVoiceInfo("en_GB-aru-medium#02", Voice.MALE, "Deep man ARU 02", "British"),
    PiperVoiceInfo("en_US-kristin-medium", Voice.FEMALE, "Kristin", "American"),
    PiperVoiceInfo("en_US-ljspeech-medium", Voice.FEMALE, "Linda", "American"),
    PiperVoiceInfo("en_GB-alba-medium", Voice.FEMALE, "Alba", "Scottish"),
    PiperVoiceInfo("en_GB-cori-medium", Voice.FEMALE, "Cori", "British"),
)


def piper_voices_for(gender: Voice):
    return [voice_info for voice_info in PIPER_VOICES if voice_info.gender == gender]


def describe_piper_voice(voice_id: str) -> str:
    voice_info = next((info for info in PIPER_VOICES if info.voice_id == voice_id), None)
    return voice_info.description if voice_info is not None else voice_id


def get_piper_voice_directory() -> Path:
    """Next to the installed app but outside its folder, so updating the app keeps the voices."""
    return get_data_folder() / "voices"


def open_voice_url(url: str, timeout: float):
    """Python from python.org has no certificates of its own on a Mac, so certifi's are used there."""
    if sys.platform != "darwin":
        return urllib.request.urlopen(url, timeout=timeout)
    import certifi

    return urllib.request.urlopen(url, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where()))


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
                 open_url: Callable = open_voice_url) -> None:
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
