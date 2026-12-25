"""Compatibility of opt-in WAV diagnostics, using the installed CLI without Csound."""

import subprocess

import numpy as np
import pytest
import soundfile as sf

from conftest import CLI


@pytest.fixture(autouse=True)
def no_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("GGSYNTH_CSOUND_LIB", str(tmp_path / "missing-library"))


def test_detailed_adds_only_details(invoke, tmp_path):
    wav = tmp_path / "stereo.wav"
    samples = np.zeros((201, 2))
    samples[88, 1] = -1.25
    sf.write(wav, samples, 8000, subtype="FLOAT")
    plain = invoke("analyze", wav)
    detailed = invoke("analyze", wav, "--detailed")
    details = detailed["data"].pop("details")
    assert detailed == plain
    assert set(plain["data"]) == {"audio", "metrics"}
    assert [w["code"] for w in plain["warnings"]] == ["PEAK_OVER_0DBFS", "TAIL_ACTIVE"]
    assert (details["peak_frame"], details["peak_time_ms"], details["peak_channel"]) == (88, 11, 1)
    assert details["window_ms"] == 20
    windows = details["rms_windows"]
    assert [(w["start_frame"], w["frames"], w["start_ms"]) for w in windows] == [
        (0, 160, 0),
        (160, 41, 20),
    ]
    assert windows[0]["rms"] > 0 and windows[0]["rms_dbfs"] is not None
    assert windows[1]["rms"] == 0 and windows[1]["rms_dbfs"] is None
    edges = [0, 30, 120, 500, 2000, 4000]
    bands = details["bands"]
    assert [(b["low_hz"], b["high_hz"]) for b in bands] == list(zip(edges, edges[1:]))
    assert all(0 <= b["energy_fraction"] <= 1 and b["mean_square"] >= 0 for b in bands)
    assert list(tmp_path.iterdir()) == [wav]


def test_window_option_enables_details_and_accepts_limits(invoke, tmp_path):
    wav = tmp_path / "silent.wav"
    sf.write(wav, np.zeros(49), 48000, subtype="PCM_24")
    for args, window_ms, frames in [
        (["--window-ms", 1], 1, [48, 1]),
        (["--detailed", "--window-ms", 60000], 60000, [49]),
    ]:
        result = invoke("analyze", wav, *args)
        assert [w["code"] for w in result["warnings"]] == ["SILENT"]
        details = result["data"]["details"]
        assert details["window_ms"] == window_ms
        assert [w["frames"] for w in details["rms_windows"]] == frames
        assert all(details[k] is None for k in ("peak_frame", "peak_time_ms", "peak_channel"))
        bands = details["bands"]
        assert [b["high_hz"] for b in bands] == [30, 120, 500, 2000, 6000, 12000, 24000]
        assert all(b["energy_fraction"] is None and b["rms_dbfs"] is None for b in bands)


def test_peak_time_uses_first_tied_sample_after_float32_export(invoke, tmp_path):
    wav = tmp_path / "rounded.wav"
    # Frame 9600 is the first exact half-scale maximum in the source. Frame
    # 6109 already rounds to -0.5 in the WAV, so it wins after decoding.
    x = 0.5 * np.sin(2 * np.pi * 55 * np.arange(10000) / 192000)
    assert np.abs(x).argmax() == 9600
    sf.write(wav, x, 192000, subtype="FLOAT")
    data = invoke("analyze", wav, "--window-ms", 1)["data"]
    assert data["metrics"]["peak"] == 0.5
    assert data["details"]["peak_frame"] == 6109
    assert data["details"]["peak_time_ms"] == pytest.approx(6109 / 192)


@pytest.mark.parametrize("args", [[], [0], [60001], ["1.5"], [20, "--window-ms", 20]])
def test_invalid_window_is_usage_before_file_access(invoke, args):
    invoke("analyze", "missing.wav", "--window-ms", *args, status=2, code="USAGE")


def test_detailed_preserves_audio_errors(invoke, tmp_path):
    wav = tmp_path / "invalid.wav"
    for subtype, sample, status, code in [
        ("PCM_32", 0.5, 3, "AUDIO_FORMAT"),
        ("FLOAT", np.nan, 5, "NONFINITE"),
    ]:
        sf.write(wav, [sample], 44100, subtype=subtype)
        plain = invoke("analyze", wav, status=status, code=code)
        assert invoke("analyze", wav, "--detailed", status=status, code=code) == plain


def test_detailed_human_output(tmp_path):
    wav = tmp_path / "mono.wav"
    sf.write(wav, np.full(1000, 0.25), 48000, subtype="PCM_16")
    plain = subprocess.check_output([CLI, "analyze", wav])
    detailed = subprocess.check_output([CLI, "analyze", wav, "--detailed"])
    assert len(detailed.splitlines()) > len(plain.splitlines())
    help_text = subprocess.check_output([CLI, "analyze", "--help"])
    assert b"--detailed" in help_text and b"--window-ms" in help_text
