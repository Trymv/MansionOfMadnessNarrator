"""Shortens the silence at the start and end of a sentence while its samples stream past.

The online voices put 0.2 s of silence before each sentence and 0.35-0.9 s after it, which is
the pause heard between sentences. Trimming some of it makes the pause shorter.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Samples quieter than this count as silence (the loudest possible is 32767).
SILENCE_LEVEL = 200
# By default keep this much silence at each end, so quiet first and last sounds are not cut off.
EDGE_MARGIN_SECONDS = 0.03
# A trim amount longer than any pause a voice makes: "remove all the silence but the kept part".
TRIM_ALL_SECONDS = 10.0
EMPTY_SAMPLES = np.zeros(0, dtype=np.int16)


@dataclass(frozen=True)
class EdgeTrim:
    """Remove up to trim_seconds of silence at one end of a sentence, but leave at least keep_seconds."""
    trim_seconds: float = 0.0
    keep_seconds: float = EDGE_MARGIN_SECONDS


NO_TRIM = EdgeTrim()


def _first_loud_index(samples: np.ndarray) -> int:
    loud_indices = np.flatnonzero(np.abs(samples.astype(np.int32)) > SILENCE_LEVEL)
    return int(loud_indices[0]) if loud_indices.size else -1


def _silent_tail_start(samples: np.ndarray) -> int:
    loud_indices = np.flatnonzero(np.abs(samples.astype(np.int32)) > SILENCE_LEVEL)
    return int(loud_indices[-1]) + 1 if loud_indices.size else 0


class SilenceTrimmer:
    def __init__(self, sample_rate: int, leading: EdgeTrim = NO_TRIM, trailing: EdgeTrim = NO_TRIM) -> None:
        self._leading_budget = int(max(0.0, leading.trim_seconds) * sample_rate)
        self._leading_keep = int(leading.keep_seconds * sample_rate)
        self._trailing_budget = int(max(0.0, trailing.trim_seconds) * sample_rate)
        self._trailing_keep = int(trailing.keep_seconds * sample_rate)
        self._is_in_leading_silence = self._leading_budget > 0
        self._leading_samples = EMPTY_SAMPLES
        self._held_tail = EMPTY_SAMPLES

    @property
    def is_trimming(self) -> bool:
        return self._leading_budget > 0 or self._trailing_budget > 0

    def feed(self, samples: np.ndarray) -> np.ndarray:
        """Returns the samples that can be played now."""
        if self._is_in_leading_silence:
            samples = self._trim_leading_silence(samples)
        return self._hold_back_tail(samples)

    def finish(self) -> np.ndarray:
        """Returns what is left to play once the sentence has ended, without most of its last silence."""
        if self._is_in_leading_silence:
            # Nothing but silence arrived: drop it all.
            return EMPTY_SAMPLES
        held_length = len(self._held_tail)
        kept_length = max(held_length - self._trailing_budget, min(self._trailing_keep, held_length))
        return self._held_tail[:kept_length]

    def _trim_leading_silence(self, samples: np.ndarray) -> np.ndarray:
        self._leading_samples = np.concatenate([self._leading_samples, samples])
        first_loud_index = _first_loud_index(self._leading_samples)
        is_budget_used_up = len(self._leading_samples) >= self._leading_budget + self._leading_keep
        if first_loud_index < 0 and not is_budget_used_up:
            return EMPTY_SAMPLES
        silence_length = first_loud_index if first_loud_index >= 0 else len(self._leading_samples)
        dropped_length = min(max(silence_length - self._leading_keep, 0), self._leading_budget)
        self._is_in_leading_silence = False
        remaining = self._leading_samples[dropped_length:]
        self._leading_samples = EMPTY_SAMPLES
        return remaining

    def _hold_back_tail(self, samples: np.ndarray) -> np.ndarray:
        """Keeps back the silence at the end of what has arrived, in case the sentence ends there.

        At most the trim amount (plus what is kept) is held back, so a pause inside a sentence is only
        held back, never lost: it is passed on as soon as sound follows it.
        """
        if self._trailing_budget == 0:
            return samples
        combined = np.concatenate([self._held_tail, samples])
        tail_start = max(_silent_tail_start(combined), len(combined) - self._trailing_budget - self._trailing_keep)
        self._held_tail = combined[tail_start:]
        return combined[:tail_start]
