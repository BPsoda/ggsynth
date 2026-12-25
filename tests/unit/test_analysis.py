import json

import numpy as np
import pytest

from ggsynth_cli.analysis import measure


def test_a07_silence():
    metrics, warnings = measure(np.zeros((5, 2), dtype=np.float32), 48000)
    assert metrics == dict(
        peak=0,
        peak_dbfs=None,
        rms=0,
        rms_dbfs=None,
        dc_offset=[0, 0],
        over_full_scale_samples=0,
        tail_rms_dbfs=None,
        spectral_centroid_hz=None,
    )
    assert [w["code"] for w in warnings] == ["SILENT"]
    json.dumps([metrics, warnings], allow_nan=False)


def test_short_stereo_and_exact_tail_window():
    x = np.zeros((961, 2), dtype=np.float32)
    x[0] = [1.0, -1.0]
    metrics, warnings = measure(x, 48000)
    assert metrics["rms"] == pytest.approx(1 / 31)
    assert metrics["rms_dbfs"] == pytest.approx(-20 * np.log10(31))
    assert metrics["peak_dbfs"] == 0
    assert metrics["over_full_scale_samples"] == 0
    assert metrics["dc_offset"] == pytest.approx([1 / 961, -1 / 961])
    assert metrics["tail_rms_dbfs"] is None
    assert warnings == []
    metrics, warnings = measure(x[:-1], 48000)
    assert metrics["tail_rms_dbfs"] == pytest.approx(metrics["rms_dbfs"])
    assert [w["code"] for w in warnings] == ["TAIL_ACTIVE"]


@pytest.mark.parametrize("frames", [1, 512, 2048, 65536, 65537, 68117])
def test_centroid_matches_independent_per_channel_windows(frames):
    x = np.random.default_rng(456).normal(scale=0.12, size=(frames, 2)).astype(np.float32)
    x[:, 1] += 0.3
    metrics, _ = measure(x, 44100)
    magnitude = np.zeros(1025)
    for start in range(0, frames, 512):
        for channel in x.T:
            data = channel[start : start + 2048]
            magnitude += np.abs(np.fft.rfft(data * np.hanning(2048)[: len(data)], n=2048))
    expected = (
        np.average(np.fft.rfftfreq(2048, 1 / 44100), weights=magnitude) if magnitude.any() else None
    )
    assert metrics["spectral_centroid_hz"] == pytest.approx(expected, abs=1e-8)
