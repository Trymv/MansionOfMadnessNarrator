import numpy as np

from mom_narrator.audio_player import scale_to_volume


def test_volume_scales_samples_and_full_volume_leaves_them_unchanged():
    samples = np.array([1000, -2000, 32767], dtype=np.int16)
    assert scale_to_volume(samples, 1.0) is samples
    assert scale_to_volume(samples, 0.5).tolist() == [500, -1000, 16383]
    assert scale_to_volume(samples, 0.0).tolist() == [0, 0, 0]
