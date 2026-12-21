"""Moves each Piper sentence to the voice's usual pitch.

Piper chooses the pitch from the words: with the same voice, one sentence can come out five or more
semitones lower than the next, which sounds like a different person. The whole sentence is shifted by one
amount, so its rise and fall stay as Piper made them. TD-PSOLA moves the pitch without changing the speed or
the sound of the voice: it cuts the speech into one-pitch-period pieces and lays them closer together (higher)
or further apart (lower).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

FRAME_SECONDS = 0.04
HOP_SECONDS = 0.01
LOWEST_PITCH_HZ = 60.0
HIGHEST_PITCH_HZ = 400.0
# A frame is voiced (has a pitch) when it repeats this well after one period (1.0 is a perfect repeat)...
MINIMUM_REPEAT_STRENGTH = 0.45
# ...and is louder than this share of the loudest frame, so breaths and pauses are left out.
MINIMUM_RELATIVE_FRAME_LOUDNESS = 0.08
# Smaller differences are not heard as a different voice, and a sentence left alone is untouched.
SEMITONES_LEFT_ALONE = 1.0
# Larger shifts start to sound processed; a sentence that far off is moved this far only.
MAXIMUM_SHIFT_SEMITONES = 4.0
UNVOICED_STEP_SECONDS = 0.01
MINIMUM_WINDOW_SUM = 0.05


def _frames(samples: np.ndarray, frame_length: int, hop_length: int) -> np.ndarray:
    frame_count = 1 + (len(samples) - frame_length) // hop_length
    starts = np.arange(frame_count)[:, None] * hop_length
    return samples[starts + np.arange(frame_length)[None, :]]


def estimate_periods(samples: np.ndarray, rate: int) -> np.ndarray:
    """The pitch period in samples for every HOP_SECONDS frame, or 0 where there is no pitch."""
    frame_length = int(rate * FRAME_SECONDS)
    hop_length = int(rate * HOP_SECONDS)
    if len(samples) < frame_length:
        return np.zeros(0)
    frames = _frames(samples.astype(np.float64), frame_length, hop_length)
    frames -= frames.mean(axis=1, keepdims=True)
    spectrum = np.fft.rfft(frames, n=2 * frame_length, axis=1)
    autocorrelation = np.fft.irfft(np.abs(spectrum) ** 2, axis=1)[:, :frame_length]
    shortest_lag = int(rate / HIGHEST_PITCH_HZ)
    longest_lag = int(rate / LOWEST_PITCH_HZ)
    best_lags = shortest_lag + np.argmax(autocorrelation[:, shortest_lag:longest_lag], axis=1)
    energies = autocorrelation[:, 0]
    repeat_strengths = autocorrelation[np.arange(len(frames)), best_lags] / np.maximum(energies, 1e-9)
    is_loud = energies > MINIMUM_RELATIVE_FRAME_LOUDNESS ** 2 * energies.max()
    is_voiced = is_loud & (repeat_strengths > MINIMUM_REPEAT_STRENGTH)
    return np.where(is_voiced, best_lags, 0).astype(np.float64)


def median_pitch_hz(samples: np.ndarray, rate: int) -> Optional[float]:
    periods = estimate_periods(samples, rate)
    voiced_periods = periods[periods > 0]
    return float(rate / np.median(voiced_periods)) if voiced_periods.size else None


def _period_at(periods: np.ndarray, sample_index: int, rate: int) -> float:
    """The pitch period around a sample (from the frame centred nearest it), or 0 where there is no pitch."""
    hop_length = int(rate * HOP_SECONDS)
    frame_centre_offset = int(rate * FRAME_SECONDS) // 2
    frame_index = int(round((sample_index - frame_centre_offset) / hop_length))
    return float(periods[min(max(frame_index, 0), len(periods) - 1)])


def find_pitch_marks(samples: np.ndarray, rate: int, periods: np.ndarray) -> list:
    """One mark per pitch period on the peak of each period, and one every UNVOICED_STEP_SECONDS elsewhere.
    Each mark is (sample index, period in samples or 0 when unvoiced)."""
    marks = []
    unvoiced_step = int(rate * UNVOICED_STEP_SECONDS)
    position = 0
    while position < len(samples):
        period = _period_at(periods, position, rate)
        if period > 0:
            search_start = max(position - int(period * 0.25), 0)
            search_end = min(position + int(period * 0.25) + 1, len(samples))
            position = search_start + int(np.argmax(samples[search_start:search_end]))
            if marks and position <= marks[-1][0]:
                position = marks[-1][0] + int(period)
        marks.append((position, period))
        position += int(period) if period > 0 else unvoiced_step
    return [mark for mark in marks if mark[0] < len(samples)]


def shift_pitch(samples: np.ndarray, rate: int, pitch_factor: float) -> np.ndarray:
    """Raises (factor above 1) or lowers the pitch of the voiced parts without changing the length."""
    periods = estimate_periods(samples, rate)
    marks = find_pitch_marks(samples, rate, periods)
    if not marks:
        return samples
    mark_positions = np.array([mark[0] for mark in marks])
    source = samples.astype(np.float64)
    output = np.zeros(len(samples))
    window_sum = np.zeros(len(samples))
    unvoiced_step = int(rate * UNVOICED_STEP_SECONDS)
    output_position = float(mark_positions[0])
    while output_position < len(samples):
        nearest_mark = _nearest_index(mark_positions, output_position)
        source_position, period = marks[nearest_mark]
        half_length = int(period) if period > 0 else unvoiced_step
        _add_grain(source, source_position, int(output_position), half_length, output, window_sum)
        output_position += period / pitch_factor if period > 0 else unvoiced_step
    is_covered = window_sum > MINIMUM_WINDOW_SUM
    output[is_covered] /= window_sum[is_covered]
    return np.clip(output, -32768, 32767).astype(np.int16)


def _nearest_index(sorted_positions: np.ndarray, position: float) -> int:
    right = int(np.searchsorted(sorted_positions, position))
    left = max(right - 1, 0)
    right = min(right, len(sorted_positions) - 1)
    return left if abs(sorted_positions[left] - position) <= abs(sorted_positions[right] - position) else right


def _add_grain(source: np.ndarray, source_centre: int, output_centre: int, half_length: int,
               output: np.ndarray, window_sum: np.ndarray) -> None:
    """Adds two periods of the source around source_centre, faded in and out, to the output at output_centre."""
    offsets = np.arange(-half_length, half_length + 1)
    window = 0.5 * (1 + np.cos(np.pi * offsets / (half_length + 1)))
    source_indices = source_centre + offsets
    output_indices = output_centre + offsets
    is_inside = ((source_indices >= 0) & (source_indices < len(source))
                 & (output_indices >= 0) & (output_indices < len(output)))
    output[output_indices[is_inside]] += source[source_indices[is_inside]] * window[is_inside]
    window_sum[output_indices[is_inside]] += window[is_inside]


def level_pitch(samples: np.ndarray, rate: int, usual_pitch_hz: Optional[float]) -> np.ndarray:
    """Shifts a sentence toward the voice's usual pitch when it is more than SEMITONES_LEFT_ALONE away."""
    sentence_pitch_hz = median_pitch_hz(samples, rate) if usual_pitch_hz else None
    if sentence_pitch_hz is None:
        return samples
    semitones_off = 12 * np.log2(usual_pitch_hz / sentence_pitch_hz)
    if abs(semitones_off) <= SEMITONES_LEFT_ALONE:
        return samples
    shift_semitones = float(np.clip(semitones_off, -MAXIMUM_SHIFT_SEMITONES, MAXIMUM_SHIFT_SEMITONES))
    return shift_pitch(samples, rate, 2 ** (shift_semitones / 12))
