"""Piper voices: the offered list, downloading them, and falling back to another voice until one is ready."""
import io
import time

import numpy as np
import pytest

from mom_narrator.audio_stream import GrowingAudio
from mom_narrator.piper_voices import (
    PIPER_VOICES, VoiceDownloader, describe_piper_voice, is_voice_downloaded, piper_voices_for, split_voice_id,
    voice_file_url,
)
from mom_narrator.settings import (
    DEFAULT_PIPER_FEMALE_VOICE, DEFAULT_PIPER_MALE_VOICE, TTS_ENGINE_ONLINE, TTS_ENGINE_PIPER, Settings,
)
from mom_narrator.speech_planner import Voice
from mom_narrator.tts_engines import (
    PiperTextToSpeech, PiperVoiceNotReadyError, TextToSpeech, level_to_steady_loudness,
    speech_rate_to_length_scale, spell_out_dotted_initials,
)

MODEL_BYTES = b"model" * 1000


class FakeResponse(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


class FakeServer:
    """Answers voice file downloads; fails every request when is_broken is set."""

    def __init__(self):
        self.requested_urls = []
        self.is_broken = False

    def open_url(self, url, timeout):
        self.requested_urls.append(url)
        if self.is_broken:
            raise OSError("no connection")
        return FakeResponse(b"{}" if url.endswith(".json") else MODEL_BYTES)


def test_seven_men_and_four_women_are_offered_including_the_defaults():
    assert len(piper_voices_for(Voice.MALE)) == 7
    assert len(piper_voices_for(Voice.FEMALE)) == 4
    offered_names = {voice_info.voice_id for voice_info in PIPER_VOICES}
    assert {DEFAULT_PIPER_MALE_VOICE, DEFAULT_PIPER_FEMALE_VOICE} <= offered_names
    assert describe_piper_voice("en_GB-alba-medium") == "Alba (Scottish)"


def test_voice_files_come_from_the_piper_voice_collection():
    assert voice_file_url("en_US-joe-medium", ".onnx") == (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/joe/medium/en_US-joe-medium.onnx")


def test_a_voice_downloads_once_with_progress(tmp_path):
    server = FakeServer()
    statuses = []
    downloader = VoiceDownloader(tmp_path, statuses.append, open_url=server.open_url)
    downloader.ensure_downloaded_in_background("en_US-joe-medium").join(5)
    assert is_voice_downloaded(tmp_path, "en_US-joe-medium")
    assert statuses[-2:] == ["Downloading voice Joe (American)... 100%", "Voice Joe (American) is ready"]
    assert downloader.ensure_downloaded_in_background("en_US-joe-medium") is None
    assert len(server.requested_urls) == 2


def test_a_failed_download_leaves_no_broken_files(tmp_path):
    server = FakeServer()
    server.is_broken = True
    statuses = []
    downloader = VoiceDownloader(tmp_path, statuses.append, open_url=server.open_url)
    downloader.ensure_downloaded_in_background("en_US-joe-medium").join(5)
    assert list(tmp_path.iterdir()) == []
    assert statuses == ["Could not download voice Joe (American); the online voice reads meanwhile"]
    server.is_broken = False
    downloader.ensure_downloaded_in_background("en_US-joe-medium").join(5)
    assert is_voice_downloaded(tmp_path, "en_US-joe-medium")


def test_speed_setting_becomes_piper_length_scale():
    assert [round(speech_rate_to_length_scale(rate), 3) for rate in (-50, 0, 50)] == [2.0, 1.0, 0.667]


class FakeOnlineEngine:
    def __init__(self):
        self.texts = []

    def synthesize_into(self, text, voice, audio):
        self.texts.append(text)
        audio.append(b"online audio")


class FakePiperEngine:
    def __init__(self, error=None):
        self.error = error

    def synthesize(self, text, voice):
        if self.error is not None:
            raise self.error
        return b"piper wave"


def make_text_to_speech(engine_name, piper_engine):
    settings = Settings(tts_engine=engine_name)
    text_to_speech = TextToSpeech(settings, piper_engine)
    online_engine = FakeOnlineEngine()
    text_to_speech._online_engine = online_engine
    return text_to_speech, online_engine


@pytest.mark.parametrize("piper_error", [PiperVoiceNotReadyError("still downloading"), RuntimeError("broken")])
def test_online_voice_reads_while_the_piper_voice_is_not_ready_or_fails(piper_error):
    text_to_speech, online_engine = make_text_to_speech(TTS_ENGINE_PIPER, FakePiperEngine(piper_error))
    audio = GrowingAudio()
    text_to_speech.synthesize_into("Hello there.", Voice.MALE, audio)
    assert online_engine.texts == ["Hello there."]
    assert audio.snapshot() == b"online audio"


def test_piper_reads_when_chosen_and_ready_but_not_when_another_voice_type_is_chosen():
    text_to_speech, online_engine = make_text_to_speech(TTS_ENGINE_PIPER, FakePiperEngine())
    audio = GrowingAudio()
    text_to_speech.synthesize_into("Hello there.", Voice.MALE, audio)
    assert (audio.snapshot(), audio.file_format, online_engine.texts) == (b"piper wave", "wav", [])
    text_to_speech, online_engine = make_text_to_speech(TTS_ENGINE_ONLINE, FakePiperEngine())
    text_to_speech.synthesize_into("Hello there.", Voice.MALE, GrowingAudio())
    assert online_engine.texts == ["Hello there."]


def test_a_voice_that_is_not_downloaded_starts_downloading_and_is_not_ready(tmp_path):
    server = FakeServer()
    downloader = VoiceDownloader(tmp_path, lambda status: None, open_url=server.open_url)
    piper_engine = PiperTextToSpeech(Settings(), downloader)
    with pytest.raises(PiperVoiceNotReadyError):
        piper_engine.synthesize("Hello there.", Voice.FEMALE)
    deadline = time.monotonic() + 5
    while not is_voice_downloaded(tmp_path, DEFAULT_PIPER_FEMALE_VOICE) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert is_voice_downloaded(tmp_path, DEFAULT_PIPER_FEMALE_VOICE)


def test_initials_are_read_letter_by_letter_without_a_full_stop():
    assert spell_out_dotted_initials('A plaque marked "W.C." by H.P. Lovecraft. Mr. Smith.') == (
        'A plaque marked "W C" by H P Lovecraft. Mr. Smith.')


def loudness_db(samples):
    speech = samples[np.abs(samples) > 300].astype(np.float64)
    return 20 * np.log10(np.sqrt(np.mean(speech ** 2)) / 32768)


def test_quiet_and_loud_sentences_end_up_equally_loud_without_clipping():
    time_axis = np.linspace(0, 1, 22050)
    quiet = (np.sin(2 * np.pi * 150 * time_axis) * 2000).astype(np.int16)
    loud = (np.sin(2 * np.pi * 150 * time_axis) * 9000).astype(np.int16)
    levels = [loudness_db(level_to_steady_loudness(samples)) for samples in (quiet, loud)]
    assert abs(levels[0] - levels[1]) < 0.5
    spiky = loud.copy()
    spiky[100] = 32000
    assert np.abs(level_to_steady_loudness(spiky).astype(np.int32)).max() <= 32767 * 0.9 + 1
    silence = np.zeros(100, dtype=np.int16)
    assert np.array_equal(level_to_steady_loudness(silence), silence)


def test_a_reader_in_a_many_reader_file_uses_that_file_and_reader():
    assert split_voice_id("en_GB-vctk-medium#p254") == ("en_GB-vctk-medium", "p254")
    assert split_voice_id("en_US-joe-medium") == ("en_US-joe-medium", None)
    deep_voice = next(info for info in PIPER_VOICES if info.voice_id == "en_GB-vctk-medium#p254")
    assert deep_voice.model_name == "en_GB-vctk-medium"
    assert voice_file_url(deep_voice.model_name, ".onnx").endswith("/en/en_GB/vctk/medium/en_GB-vctk-medium.onnx")
    assert describe_piper_voice("en_GB-vctk-medium#p254") == "Deep man p254 (British)"


def test_choosing_a_reader_that_is_not_downloaded_downloads_its_file(tmp_path):
    started_downloads = []

    class RecordingDownloader:
        voice_directory = tmp_path

        def is_downloaded(self, model_name):
            return False

        def ensure_downloaded_in_background(self, model_name):
            started_downloads.append(model_name)

    piper_engine = PiperTextToSpeech(Settings(piper_male_voice="en_GB-aru-medium#02"), RecordingDownloader())
    with pytest.raises(PiperVoiceNotReadyError, match="Deep man ARU 02"):
        piper_engine.synthesize("Hello.", Voice.MALE)
    assert started_downloads == ["en_GB-aru-medium"]
