"""Independent checks for band energy, sample-peak location and non-overlapping RMS."""

import numpy as np
import pytest

from ggsynth_cli.analysis import details


def test_a19_exact_edges_and_opposite_channels():
    # Coherent tones at every boundary, including DC and Nyquist. The 120 Hz
    # component belongs to the next band and Nyquist occurs only once.
    sr = 48000
    t = np.arange(sr) / sr
    edges = [0, 30, 120, 500, 2000, 6000, 12000, 24000]
    levels = np.arange(1, 9) / 64
    x = sum(level * np.cos(2 * np.pi * hz * t) for level, hz in zip(levels, edges))
    samples = np.column_stack((x, -x)).astype(np.float32)
    result = details(samples, sr, 20)
    bands = result["bands"]
    assert [(b["low_hz"], b["high_hz"]) for b in bands] == list(zip(edges, edges[1:]))
    expected = levels**2
    expected[1:-1] /= 2
    expected[-2] += expected[-1]
    expected = expected[:-1]
    for band, ms in zip(bands, expected):
        assert band["mean_square"] == pytest.approx(ms, rel=1e-6)
        assert band["rms_dbfs"] == pytest.approx(10 * np.log10(ms), abs=1e-5)
        assert band["energy_fraction"] == pytest.approx(ms / expected.sum(), rel=1e-6)


@pytest.mark.parametrize("n", [1, 2, 11, 1001, 32000, 32001, 65007])
def test_bands_match_two_sided_dft_and_conserve_power(n):
    sr = 8000
    x = np.random.default_rng(87).normal(size=(n, 2)).astype(np.float32)
    result = details(x, sr, 31)
    length = min(n, 32000)
    assert result["band_fft_frames"] == length
    frequencies = abs(np.fft.fftfreq(length) * sr)
    power = np.zeros(length)
    for start in range(0, n, length):
        for channel in x[start : start + length].T:
            power += np.abs(np.fft.fft(channel.astype(float), n=length)) ** 2 / length
    bands = result["bands"]
    for i, band in enumerate(bands):
        mask = frequencies >= band["low_hz"]
        if i + 1 < len(bands):
            mask &= frequencies < band["high_hz"]
        expected = power[mask].sum() / x.size
        assert band["mean_square"] == pytest.approx(expected, abs=1e-12)
        if expected == 0:
            assert band["rms_dbfs"] is None
    assert sum(b["energy_fraction"] for b in bands) == pytest.approx(1)
    assert sum(b["mean_square"] for b in bands) == pytest.approx(np.mean(x.astype(float) ** 2))


def test_peak_ties_in_and_across_fft_blocks():
    x = np.zeros((64004, 2), dtype=np.float32)
    x[0] = [0.25, 0.25]
    x[32001] = [0, -1.5]
    x[32002] = [1.5, 1.5]
    x[-1] = [-1.5, 1.5]
    result = details(x, 8000, 500)
    assert result["peak_frame"] == 32001
    assert result["peak_channel"] == 1
    assert result["peak_time_ms"] == 4000.125
    x[32001, 0] = 1.5
    assert details(x, 8000, 500)["peak_channel"] == 0


def test_rounded_boundaries_do_not_drift_and_last_window_is_unpadded():
    sr = 11025
    x = np.linspace(-1, 1, sr + 1, dtype=np.float32)
    windows = details(x, sr, 20)["rms_windows"]
    assert [w["frames"] for w in windows] == [221, 220] * 25 + [1]
    start = 0
    for w in windows:
        assert w["start_frame"] == start
        assert w["start_ms"] == pytest.approx(start * 1000 / sr)
        segment = x[start : start + w["frames"]].astype(float)
        rms = np.linalg.norm(segment) / np.sqrt(len(segment))
        assert w["rms"] == pytest.approx(rms)
        assert w["rms_dbfs"] == pytest.approx(20 * np.log10(rms))
        start += w["frames"]
    assert start == len(x)


@pytest.mark.parametrize("value", [0, -1, 60001, 1.5, True])
def test_invalid_window_rejected_before_computation(value):
    with pytest.raises(ValueError, match="window_ms"):
        details(np.ones(1, dtype=np.float32), 8000, value)
