"""Reading must never hang: audio that never comes, or stops coming, is given up after a time limit."""
import gc
import threading
import time

import miniaudio
import pytest

from mom_narrator import audio_player
from mom_narrator.audio_stream import GrowingAudio


def has_sound_device():
    try:
        miniaudio.PlaybackDevice().close()
    except miniaudio.MiniaudioError:
        return False
    return True


# GitHub's Windows computers have no sound card.
needs_sound_device = pytest.mark.skipif(not has_sound_device(), reason="this computer has no sound device")


def test_waiting_for_audio_that_never_comes_times_out():
    start = time.monotonic()
    assert not GrowingAudio().wait_until_playable(2000, threading.Event(), timeout_seconds=0.3)
    assert time.monotonic() - start < 1.0


def test_waiting_for_audio_returns_once_enough_has_arrived():
    audio = GrowingAudio()
    threading.Timer(0.1, lambda: audio.append(b"x" * 3000)).start()
    assert audio.wait_until_playable(2000, threading.Event(), timeout_seconds=5)


def test_partial_audio_that_never_finishes_does_not_count_as_playable():
    audio = GrowingAudio()
    audio.append(b"x" * 100)
    assert not audio.wait_until_playable(2000, threading.Event(), timeout_seconds=0.2)


@needs_sound_device
def test_playback_gives_up_when_the_arriving_audio_stalls(monkeypatch):
    monkeypatch.setattr(audio_player, "STALLED_PLAYBACK_SECONDS", 0.5)
    audio = GrowingAudio()
    audio.file_format = "wav"
    with open(__file__.replace("test_hang_protection.py", "silence.wav"), "rb") as wave_file:
        wave_bytes = wave_file.read()
    audio.append(wave_bytes[:len(wave_bytes) // 2])
    start = time.monotonic()
    assert audio_player.play_audio(audio, threading.Event(), get_volume=lambda: 0.0)
    assert time.monotonic() - start < 4


def test_a_stalled_online_voice_hands_the_sentence_to_the_offline_voice(monkeypatch):
    import asyncio

    from mom_narrator import tts_engines
    from mom_narrator.settings import Settings
    from mom_narrator.speech_planner import Voice

    async def stall_forever(text, voice, audio):
        await asyncio.sleep(60)

    monkeypatch.setattr(tts_engines, "ONLINE_SENTENCE_TIMEOUT_SECONDS", 0.3)
    speech = tts_engines.TextToSpeech(Settings())
    monkeypatch.setattr(speech._online_engine, "_stream_into", stall_forever)
    monkeypatch.setattr(speech._offline_engine, "synthesize", lambda text, voice: b"offline wave")
    audio = GrowingAudio()
    start = time.monotonic()
    speech.synthesize_into("The door creaks open.", Voice.MALE, audio)
    assert (audio.snapshot(), audio.is_complete) == (b"offline wave", True)
    assert time.monotonic() - start < 2


@needs_sound_device
def test_garbage_collection_during_playback_does_not_free_the_arriving_audio(monkeypatch):
    monkeypatch.setattr(audio_player, "STALLED_PLAYBACK_SECONDS", 0.5)
    audio = GrowingAudio()
    audio.file_format = "wav"
    with open(__file__.replace("test_hang_protection.py", "silence.wav"), "rb") as wave_file:
        audio.append(wave_file.read())
    is_playing = threading.Event()
    is_playing.set()

    def collect_garbage_while_playing():
        while is_playing.is_set():
            gc.collect()

    collector = threading.Thread(target=collect_garbage_while_playing, daemon=True)
    collector.start()
    try:
        assert audio_player.play_audio(audio, threading.Event(), get_volume=lambda: 0.0)
    finally:
        is_playing.clear()
        collector.join()
