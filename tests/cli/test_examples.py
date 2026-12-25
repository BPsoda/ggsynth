import numpy as np
import pytest
import soundfile as sf

from conftest import EXAMPLES


@pytest.mark.parametrize("name,ms", [("laser", 1120), ("notice", 816), ("impact", 3260)])
def test_gallery_patches(invoke, tmp_path, name, ms):
    result = invoke(
        "render", EXAMPLES / name, "--strict", "--probe", "dry", "--probe", "wet", "-o", "take"
    )
    assert not result["warnings"]
    for file in ("master.wav", "probe.dry.wav", "probe.wet.wav"):
        audio, sr = sf.read(tmp_path / "take" / file)
        assert sr == 48000 and len(audio) == ms * 48
        assert np.isfinite(audio).all() and np.any(audio)
    data = invoke("analyze", "take/master.wav", "--detailed")["data"]
    assert data["metrics"] == result["data"]["metrics"]
    assert data["audio"]["channels"] == 2
    if name == "impact":
        # A regression in floor filtering previously cut the 30–120 Hz share to 6%.
        low = next(b for b in data["details"]["bands"] if b["low_hz"] == 30)
        assert low["energy_fraction"] > 0.35


def test_a10_two_voices_shared_delay(invoke, tmp_path):
    reply = invoke("render", EXAMPLES / "echo", "--probe", "wet", "--probe", "dry", "-o", "take")
    assert not reply["warnings"]
    out = tmp_path / "take"
    dry, sr = sf.read(out / "probe.dry.wav")
    wet, _ = sf.read(out / "probe.wet.wav")
    master, _ = sf.read(out / "master.wav")
    assert sr == 48000
    assert len(master) == len(dry) == len(wet) == 16800
    for samples, end_ms in [(dry, 190), (wet, 270)]:
        last = np.flatnonzero(np.abs(samples) > 1e-6)[-1]
        assert last * 1000 / sr == pytest.approx(end_ms, abs=2)
    np.testing.assert_array_equal(wet[:3840], 0)
    np.testing.assert_array_equal(wet[3840:], dry[:-3840])
    np.testing.assert_allclose(master, dry + 0.5 * wet, atol=1e-7)


def test_a18_local_single_sample_feedback(invoke, tmp_path):
    for index in range(10):
        out = tmp_path / f"take-{index}"
        data = invoke("render", EXAMPLES / "feedback", "-o", out)["data"]
        assert data["audio"]["ksmps"] == 64
        assert data["resolved_params"] == {"gain": 0.5}
        samples, sr = sf.read(out / "master.wav")
        assert sr == 48000 and samples[0] == 0.5
        np.testing.assert_array_equal(samples[:5] / samples[0], [1, 0.5, 0.25, 0.125, 0.0625])
        if index == 0:
            baseline = samples
        else:
            np.testing.assert_array_equal(samples, baseline)
