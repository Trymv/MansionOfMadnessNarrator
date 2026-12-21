"""Moving a Piper sentence to its voice's usual pitch."""
import numpy as np

from mom_narrator.piper_voices import PIPER_VOICES, usual_pitch_of
from mom_narrator.pitch_leveler import level_pitch, median_pitch_hz, shift_pitch

RATE = 22050


def voiced_sound(pitch_hz, seconds=1.0):
    """A buzz with a few overtones, like a held vowel."""
    time_axis = np.arange(int(RATE * seconds)) / RATE
    wave_shape = sum(np.sin(2 * np.pi * pitch_hz * harmonic * time_axis) / harmonic for harmonic in (1, 2, 3, 4))
    return (wave_shape * 6000).astype(np.int16)


def test_the_pitch_of_a_voiced_sound_is_found():
    assert abs(median_pitch_hz(voiced_sound(120), RATE) - 120) < 3


def test_shifting_moves_the_pitch_and_keeps_the_length():
    sound = voiced_sound(150)
    lowered = shift_pitch(sound, RATE, 0.8)
    assert len(lowered) == len(sound)
    assert abs(median_pitch_hz(lowered, RATE) - 120) < 5


def test_a_sentence_far_from_the_usual_pitch_is_moved_and_a_close_one_is_untouched():
    high_sentence = voiced_sound(130)
    assert abs(median_pitch_hz(level_pitch(high_sentence, RATE, 110.0), RATE) - 110) < 5
    close_sentence = voiced_sound(113)
    assert level_pitch(close_sentence, RATE, 110.0) is close_sentence


def test_silence_and_unknown_voices_are_left_alone():
    silence = np.zeros(RATE, dtype=np.int16)
    assert level_pitch(silence, RATE, 110.0) is silence
    sound = voiced_sound(150)
    assert level_pitch(sound, RATE, None) is sound
    assert usual_pitch_of("not-a-voice") is None


def test_every_offered_voice_has_a_usual_pitch():
    assert all(60 < usual_pitch_of(info.model_name) < 300 for info in PIPER_VOICES)
