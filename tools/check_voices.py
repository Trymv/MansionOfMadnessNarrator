"""Checks that each voice type can speak on this computer. Used by the automatic tests on GitHub.

Piper voices are downloaded to a temporary folder. The online voices depend on Microsoft's service, so a failure
there is only reported.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mom_narrator.audio_stream import GrowingAudio  # noqa: E402
from mom_narrator.piper_voices import VoiceDownloader  # noqa: E402
from mom_narrator.settings import Settings  # noqa: E402
from mom_narrator.speech_planner import Voice  # noqa: E402
from mom_narrator.tts_engines import EdgeTextToSpeech, PiperTextToSpeech, create_offline_engine  # noqa: E402
from temporary_folder import temporary_folder  # noqa: E402

SAMPLE_TEXT = "Something is waiting in the dark."
MINIMUM_AUDIO_BYTES = 5000


def can_speak(name: str, make_audio_size: Callable[[Voice], int]) -> bool:
    is_working = True
    for voice in (Voice.FEMALE, Voice.MALE):
        try:
            byte_count = make_audio_size(voice)
        except Exception as error:  # the point is to report whatever goes wrong
            print(f"FAIL  {name}, {voice.value}: {error!r}")
            is_working = False
        else:
            is_long_enough = byte_count >= MINIMUM_AUDIO_BYTES
            print(f"{'PASS' if is_long_enough else 'FAIL'}  {name}, {voice.value}: {byte_count} bytes")
            is_working = is_working and is_long_enough
    return is_working


def make_online_audio_size(voice: Voice) -> int:
    audio = GrowingAudio()
    EdgeTextToSpeech(Settings()).synthesize_into(SAMPLE_TEXT, voice, audio)
    return audio.byte_count


def make_piper_audio_size(voice_folder: Path, voice: Voice) -> int:
    downloader = VoiceDownloader(voice_folder, lambda status: None)
    engine = PiperTextToSpeech(Settings(), downloader)
    download = downloader.ensure_downloaded_in_background(engine.chosen_voice_id(voice).split("#")[0])
    if download is not None:
        download.join()
    return len(engine.synthesize(SAMPLE_TEXT, voice))


def main() -> int:
    is_system_ok = can_speak("System voices", lambda voice: len(create_offline_engine(Settings()).synthesize(SAMPLE_TEXT, voice)))
    with temporary_folder() as voice_folder:
        is_piper_ok = can_speak("Piper voices", lambda voice: make_piper_audio_size(Path(voice_folder), voice))
    can_speak("Online voices", make_online_audio_size)
    return 0 if is_system_ok and is_piper_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
