"""Text-to-speech engines. Each turns one sentence into encoded audio (MP3 or WAV bytes).

All synthesis runs on one worker thread (see ReaderController), because Windows speech (SAPI)
objects belong to the thread that created them.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from typing import Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

import numpy as np

from .audio_stream import MP3_FORMAT, WAV_FORMAT, GrowingAudio
from .piper_voices import VoiceDownloader, describe_piper_voice, model_path, split_voice_id
from .settings import TTS_ENGINE_PIPER, TTS_ENGINE_SYSTEM, Settings
from .speech_planner import Voice

LOGGER = logging.getLogger(__name__)

FEMALE_VOICE_PATTERN = re.compile(
    r"\b(female|zira|hazel|susan|catherine|heera|eva|linda|jenny|aria|sonia|libby|samantha|karen|moira|tessa)\b",
    re.IGNORECASE,
)
MALE_VOICE_PATTERN = re.compile(
    r"\b(male|david|mark|george|james|richard|ravi|guy|ryan|daniel|alex|fred)\b", re.IGNORECASE,
)
# Windows 10/11 keep their newer voices (such as George and Mark) in the OneCore registry key.
WINDOWS_VOICE_REGISTRY_KEYS = (
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices",
    r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
)
SAPI_CREATE_FOR_WRITE = 3
SAPI_SPEAK_XML = 8
# When no male voice is installed, a female voice with a lowered pitch is used instead.
SAPI_LOWERED_PITCH = -8
ESPEAK_VOICES = {Voice.FEMALE: "en-gb+f3", Voice.MALE: "en-gb+m3"}
# Voices that every Mac has.
MAC_VOICES = {Voice.FEMALE: "Samantha", Voice.MALE: "Daniel"}
DEFAULT_WORDS_PER_MINUTE = 175
# After the online engine fails, use the offline one for this long before trying online again.
ONLINE_RETRY_DELAY_SECONDS = 60
# edge-tts itself waits up to 60 s for data and retries, so a stalled connection could mean minutes of
# silence. A sentence normally arrives in 1-5 s; after this long the offline voice reads it instead.
ONLINE_SENTENCE_TIMEOUT_SECONDS = 20
EXTERNAL_COMMAND_TIMEOUT_SECONDS = 30


# Piper takes the full stop in "Mr. Vanderbilt" for the end of a sentence and pauses there for about half a second.
# Only before a name, so a full stop that ends a sentence stays.
TITLE_BEFORE_NAME_PATTERN = re.compile(r"\b(Mr|Mrs|Ms|Dr|Prof)\.(?=\s+[A-Z])")
SPOKEN_TITLES = {"Dr": "Doctor", "Prof": "Professor"}


def write_titles_without_full_stop(text: str) -> str:
    return TITLE_BEFORE_NAME_PATTERN.sub(lambda match: SPOKEN_TITLES.get(match.group(1), match.group(1)), text)


def is_female_voice_description(description: str) -> bool:
    return FEMALE_VOICE_PATTERN.search(description) is not None


def is_male_voice_description(description: str) -> bool:
    return MALE_VOICE_PATTERN.search(description) is not None and not is_female_voice_description(description)


def choose_voice_index(descriptions: List[str], wanted_voice: Voice, configured_name: str) -> Optional[int]:
    """Picks a voice by configured name first, then by known male or female voice names."""
    if configured_name:
        configured_match = next(
            (index for index, description in enumerate(descriptions) if configured_name.lower() in description.lower()),
            None,
        )
        if configured_match is not None:
            return configured_match
    is_wanted = is_female_voice_description if wanted_voice == Voice.FEMALE else is_male_voice_description
    return next((index for index, description in enumerate(descriptions) if is_wanted(description)), None)


def _read_and_delete_file(path: str) -> bytes:
    try:
        with open(path, "rb") as audio_file:
            return audio_file.read()
    finally:
        os.remove(path)


def _create_temporary_wave_path() -> str:
    file_descriptor, wave_path = tempfile.mkstemp(suffix=".wav", prefix="mom-narrator-")
    os.close(file_descriptor)
    return wave_path


class EdgeTextToSpeech:
    """Microsoft Edge neural voices through the edge-tts package. Needs an internet connection."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._event_loop: Optional[asyncio.AbstractEventLoop] = None

    def synthesize_into(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        """Appends MP3 audio as it arrives, so playback can start before the whole sentence is done."""
        # One long-lived selector loop: Windows' default proactor loop prints "Event loop is closed" noise.
        if self._event_loop is None:
            self._event_loop = asyncio.SelectorEventLoop()
        audio.file_format = MP3_FORMAT
        self._event_loop.run_until_complete(
            asyncio.wait_for(self._stream_into(text, voice, audio), ONLINE_SENTENCE_TIMEOUT_SECONDS)
        )

    async def _stream_into(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        import edge_tts

        is_female = voice == Voice.FEMALE
        voice_name = self._settings.edge_female_voice if is_female else self._settings.edge_male_voice
        pitch_hz = self._settings.edge_female_pitch_hz if is_female else self._settings.edge_male_pitch_hz
        communicate = edge_tts.Communicate(
            text, voice_name, rate=f"{self._settings.speech_rate_percent:+d}%", pitch=f"{pitch_hz:+d}Hz",
        )
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.append(chunk["data"])
        if audio.byte_count == 0:
            raise RuntimeError("edge-tts returned no audio")


class WindowsSapiTextToSpeech:
    """The voices installed in Windows, through the SAPI COM interface. Works offline."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._sapi_voice = None
        self._voice_tokens: List[Tuple[str, object]] = []

    def _initialize(self) -> None:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        self._sapi_voice = comtypes.client.CreateObject("SAPI.SpVoice")
        for registry_key in WINDOWS_VOICE_REGISTRY_KEYS:
            self._voice_tokens.extend(self._list_voice_tokens(registry_key))
        LOGGER.info("Windows voices: %s", ", ".join(description for description, _ in self._voice_tokens))

    @staticmethod
    def _list_voice_tokens(registry_key: str) -> List[Tuple[str, object]]:
        import comtypes
        import comtypes.client

        try:
            category = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
            category.SetId(registry_key, False)
            tokens = category.EnumerateTokens()
            return [(tokens.Item(index).GetDescription(), tokens.Item(index)) for index in range(tokens.Count)]
        except comtypes.COMError as error:
            LOGGER.info("No voices under %s: %s", registry_key, error)
            return []

    def _select_voice(self, voice: Voice) -> bool:
        """Selects the voice and returns True when a stand-in with lowered pitch is needed."""
        configured_name = self._settings.system_female_voice if voice == Voice.FEMALE else self._settings.system_male_voice
        descriptions = [description for description, _ in self._voice_tokens]
        voice_index = choose_voice_index(descriptions, voice, configured_name)
        if voice_index is None and self._voice_tokens:
            self._sapi_voice.Voice = self._voice_tokens[0][1]
            return voice == Voice.MALE
        if voice_index is not None:
            self._sapi_voice.Voice = self._voice_tokens[voice_index][1]
        return False

    def synthesize(self, text: str, voice: Voice) -> bytes:
        import comtypes.client

        if self._sapi_voice is None:
            self._initialize()
        needs_lowered_pitch = self._select_voice(voice)
        self._sapi_voice.Rate = max(-10, min(10, round(self._settings.speech_rate_percent / 10)))
        spoken_xml = escape(text)
        if needs_lowered_pitch:
            spoken_xml = f'<pitch absmiddle="{SAPI_LOWERED_PITCH}">{spoken_xml}</pitch>'
        wave_path = _create_temporary_wave_path()
        file_stream = comtypes.client.CreateObject("SAPI.SpFileStream")
        file_stream.Open(wave_path, SAPI_CREATE_FOR_WRITE)
        try:
            self._sapi_voice.AudioOutputStream = file_stream
            self._sapi_voice.Speak(spoken_xml, SAPI_SPEAK_XML)
        finally:
            file_stream.Close()
        return _read_and_delete_file(wave_path)


class CommandLineTextToSpeech:
    """eSpeak NG on Linux, or the built-in "say" command on macOS. Works offline."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _words_per_minute(self) -> int:
        return int(DEFAULT_WORDS_PER_MINUTE * (1 + self._settings.speech_rate_percent / 100))

    def _build_command(self, text: str, voice: Voice, wave_path: str) -> List[str]:
        configured_name = self._settings.system_female_voice if voice == Voice.FEMALE else self._settings.system_male_voice
        if sys.platform == "darwin":
            command = ["say", "--data-format=LEI16@22050", "-o", wave_path, "-r", str(self._words_per_minute())]
            return command + ["-v", configured_name or MAC_VOICES[voice], text]
        espeak_program = shutil.which("espeak-ng") or shutil.which("espeak")
        if espeak_program is None:
            raise RuntimeError("Install espeak-ng for offline voices (for example: sudo apt install espeak-ng)")
        espeak_voice = configured_name or ESPEAK_VOICES[voice]
        return [espeak_program, "-v", espeak_voice, "-s", str(self._words_per_minute()), "-w", wave_path, text]

    def synthesize(self, text: str, voice: Voice) -> bytes:
        wave_path = _create_temporary_wave_path()
        subprocess.run(self._build_command(text, voice, wave_path), check=True, timeout=EXTERNAL_COMMAND_TIMEOUT_SECONDS,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return _read_and_delete_file(wave_path)


# Piper makes some sentences louder than others, which sounds like the voice changing between sentences.
# Every sentence is set to this loudness instead (about that of the online voices), measured over the
# samples louder than SPEECH_LEVEL, so the pauses do not count.
PIPER_TARGET_LOUDNESS_DB = -17.0
PIPER_PEAK_LIMIT = 0.9 * 32767
SPEECH_LEVEL = 300
MAXIMUM_PIPER_GAIN = 4.0
# Piper ends a sentence at every full stop, so initials such as "W.C." or "H.P." get a pause in the middle
# of a sentence. Spelled "W C" they are read letter by letter without one.
DOTTED_INITIALS_PATTERN = re.compile(r"\b(?:[A-Z]\.){2,}")


def spell_out_dotted_initials(text: str) -> str:
    return DOTTED_INITIALS_PATTERN.sub(lambda match: " ".join(match.group(0).replace(".", "")), text)


def level_to_steady_loudness(samples: np.ndarray) -> np.ndarray:
    """Scales a sentence to PIPER_TARGET_LOUDNESS_DB without letting its loudest sample clip."""
    speech = samples[np.abs(samples) > SPEECH_LEVEL].astype(np.float64)
    if speech.size == 0:
        return samples
    current_loudness = np.sqrt(np.mean(speech ** 2))
    target_loudness = 32768 * 10 ** (PIPER_TARGET_LOUDNESS_DB / 20)
    peak = float(np.abs(samples).max())
    gain = min(target_loudness / current_loudness, PIPER_PEAK_LIMIT / peak, MAXIMUM_PIPER_GAIN)
    return np.clip(samples.astype(np.float64) * gain, -32768, 32767).astype(np.int16)


def _speaker_number(piper_voice, voice_id: str) -> Optional[int]:
    """Piper's number for the chosen reader in a file of many readers; None for a file with one reader."""
    speaker = split_voice_id(voice_id)[1]
    if speaker is None:
        return None
    speaker_numbers = piper_voice.config.speaker_id_map
    if speaker not in speaker_numbers:
        raise RuntimeError(f"The Piper voice file has no reader {speaker}")
    return speaker_numbers[speaker]


class PiperVoiceNotReadyError(RuntimeError):
    """The chosen Piper voice is still downloading (or could not be downloaded)."""


def _import_piper_voice_class():
    try:
        from piper_tts import PiperVoice
    except ImportError:  # piper-tts before 1.9 only has the old package name
        from piper import PiperVoice
    return PiperVoice


def _import_synthesis_config_class():
    try:
        from piper_tts import SynthesisConfig
    except ImportError:  # piper-tts before 1.9 only has the old package name
        from piper import SynthesisConfig
    return SynthesisConfig


def speech_rate_to_length_scale(speech_rate_percent: int) -> float:
    """Piper sets speed as the length of the speech: +50% speed is 1/1.5 of the normal length."""
    return 1 / (1 + speech_rate_percent / 100)


class PiperTextToSpeech:
    """Piper voices, which run on this computer: offline, and the sound starts in about 0.1 s."""

    def __init__(self, settings: Settings, downloader: VoiceDownloader) -> None:
        self._settings = settings
        self._downloader = downloader
        self._lock = threading.Lock()
        self._loaded_voices: Dict[str, object] = {}

    def chosen_voice_id(self, voice: Voice) -> str:
        return self._settings.piper_female_voice if voice == Voice.FEMALE else self._settings.piper_male_voice

    def load_voice(self, voice_id: str):
        """Loading takes about a second, so each voice file is loaded once and kept (readers in one file share it)."""
        model_name = split_voice_id(voice_id)[0]
        with self._lock:
            if model_name not in self._loaded_voices:
                if not self._downloader.is_downloaded(model_name):
                    self._downloader.ensure_downloaded_in_background(model_name)
                    raise PiperVoiceNotReadyError(f"{describe_piper_voice(voice_id)} is not downloaded yet")
                piper_voice_class = _import_piper_voice_class()
                self._loaded_voices[model_name] = piper_voice_class.load(
                    str(model_path(self._downloader.voice_directory, model_name)))
            return self._loaded_voices[model_name]

    def synthesize(self, text: str, voice: Voice) -> bytes:
        voice_id = self.chosen_voice_id(voice)
        piper_voice = self.load_voice(voice_id)
        # Piper's own volume boost is per sentence and makes the loudness jump; level_to_steady_loudness
        # sets every sentence to the same loudness instead.
        synthesis_config = _import_synthesis_config_class()(
            speaker_id=_speaker_number(piper_voice, voice_id),
            length_scale=speech_rate_to_length_scale(self._settings.speech_rate_percent), normalize_audio=False)
        chunks = list(piper_voice.synthesize(spell_out_dotted_initials(text), syn_config=synthesis_config))
        if not chunks:
            raise RuntimeError("Piper returned no audio")
        samples = np.concatenate([np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16) for chunk in chunks])
        wave_buffer = io.BytesIO()
        with wave.open(wave_buffer, "wb") as wave_file:
            wave_file.setframerate(chunks[0].sample_rate)
            wave_file.setsampwidth(chunks[0].sample_width)
            wave_file.setnchannels(chunks[0].sample_channels)
            wave_file.writeframes(level_to_steady_loudness(samples).tobytes())
        return wave_buffer.getvalue()


def create_offline_engine(settings: Settings):
    if sys.platform == "win32":
        return WindowsSapiTextToSpeech(settings)
    return CommandLineTextToSpeech(settings)


class TextToSpeech:
    """Uses the engine chosen in the settings, and falls back on errors: a Piper voice that is not downloaded
    yet falls back to the online voice, and the online voice falls back to the system voice."""

    def __init__(self, settings: Settings, piper_engine: Optional[PiperTextToSpeech] = None) -> None:
        self._settings = settings
        self._online_engine = EdgeTextToSpeech(settings)
        self._offline_engine = create_offline_engine(settings)
        self._piper_engine = piper_engine
        self._online_failed_at: Optional[float] = None

    def _should_try_online(self) -> bool:
        if self._settings.tts_engine == TTS_ENGINE_SYSTEM:
            return False
        return self._online_failed_at is None or time.monotonic() - self._online_failed_at > ONLINE_RETRY_DELAY_SECONDS

    def _try_piper_into(self, text: str, voice: Voice, audio: GrowingAudio) -> bool:
        """Returns False when Piper could not read the text, so another engine reads it instead."""
        if self._settings.tts_engine != TTS_ENGINE_PIPER or self._piper_engine is None:
            return False
        try:
            wave_bytes = self._piper_engine.synthesize(text, voice)
        except PiperVoiceNotReadyError as error:
            LOGGER.info("Using the online voice: %s", error)
            return False
        except Exception as error:  # a broken voice file or a Piper bug must not stop the reading
            LOGGER.warning("Piper voice failed, using another voice instead: %s", error)
            return False
        audio.file_format = WAV_FORMAT
        audio.append(wave_bytes)
        return True

    def _synthesize_offline_into(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        audio.file_format = WAV_FORMAT
        audio.append(self._offline_engine.synthesize(text, voice))

    def _try_online_then_offline(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        try:
            self._online_engine.synthesize_into(text, voice, audio)
        except Exception as error:  # edge-tts raises many network and protocol error types
            self._online_failed_at = time.monotonic()
            if audio.byte_count > 0:
                raise
            LOGGER.warning("Online voice failed, using the offline voice instead: %s", error)
            self._synthesize_offline_into(text, voice, audio)

    def _synthesize_without_piper_into(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        if self._should_try_online():
            self._try_online_then_offline(text, voice, audio)
        else:
            self._synthesize_offline_into(text, voice, audio)

    def synthesize_into(self, text: str, voice: Voice, audio: GrowingAudio) -> None:
        """Fills audio with the spoken text and always marks it finished, with the error if one happened."""
        text = write_titles_without_full_stop(text)
        try:
            is_read_by_piper = self._try_piper_into(text, voice, audio)
            if not is_read_by_piper:
                self._synthesize_without_piper_into(text, voice, audio)
            audio.finish()
        except Exception as error:  # report any engine failure to the player instead of hanging it
            audio.finish(error)
            raise
