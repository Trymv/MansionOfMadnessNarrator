"""Silence trimming on a fake sentence: 0.2 s silence, 0.5 s sound, 0.8 s silence, fed in small chunks."""
import numpy as np

from mom_narrator.silence_trimmer import TRIM_ALL_SECONDS, EdgeTrim, SilenceTrimmer

SAMPLE_RATE = 1000
CHUNK_SIZE = 37


def make_sentence():
    return np.concatenate([
        np.zeros(200, dtype=np.int16), np.full(500, 5000, dtype=np.int16), np.zeros(800, dtype=np.int16),
    ])


def run_trimmer(trimmer, samples):
    pieces = [trimmer.feed(samples[start:start + CHUNK_SIZE]) for start in range(0, len(samples), CHUNK_SIZE)]
    return np.concatenate(pieces + [trimmer.finish()])


def test_no_trim_keeps_every_sample():
    sentence = make_sentence()
    assert np.array_equal(run_trimmer(SilenceTrimmer(SAMPLE_RATE), sentence), sentence)


def test_trim_shortens_both_ends_but_keeps_the_sound_and_a_margin():
    output = run_trimmer(SilenceTrimmer(SAMPLE_RATE, EdgeTrim(0.1), EdgeTrim(0.5)), make_sentence())
    loud = np.flatnonzero(output)
    assert loud[0] == 100
    assert len(loud) == 500
    assert len(output) - (loud[-1] + 1) == 300


def test_trim_larger_than_the_silence_keeps_a_small_margin():
    output = run_trimmer(SilenceTrimmer(SAMPLE_RATE, EdgeTrim(1.0), EdgeTrim(2.0)), make_sentence())
    loud = np.flatnonzero(output)
    assert loud[0] == 30
    assert len(output) - (loud[-1] + 1) == 30


def test_a_pause_inside_a_sentence_is_kept():
    sentence = np.concatenate([np.full(100, 5000, dtype=np.int16), np.zeros(600, dtype=np.int16),
                               np.full(100, 5000, dtype=np.int16)])
    output = run_trimmer(SilenceTrimmer(SAMPLE_RATE, EdgeTrim(0.2), EdgeTrim(0.2)), sentence)
    assert np.array_equal(output, sentence)


def test_a_gap_can_be_cut_down_to_a_set_length():
    trimmer = SilenceTrimmer(SAMPLE_RATE, EdgeTrim(TRIM_ALL_SECONDS, keep_seconds=0.05),
                             EdgeTrim(TRIM_ALL_SECONDS, keep_seconds=0.15))
    output = run_trimmer(trimmer, make_sentence())
    loud = np.flatnonzero(output)
    assert loud[0] == 50
    assert len(output) - (loud[-1] + 1) == 150