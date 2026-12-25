import hashlib
import json

import numpy as np
import pytest
import soundfile as sf

from ggsynth_cli.analysis import measure
from ggsynth_cli.artifacts import analyze, write_run
from ggsynth_cli.protocol import Failure


def test_a08_a16_float_roundtrip_run_hashes_and_antiphase(tmp_path, monkeypatch):
    monkeypatch.setenv("OPCODE7DIR64", "plugins")
    x = np.array([1.2, 0, -1.2, -1.0, 0.5], dtype=np.float32)
    master = np.stack((x, -x), axis=1)
    metrics, warnings = measure(master, 48000)
    parts = dict(frames=len(x), metrics=metrics, warnings=warnings, inputs=[{"path": "素材"}])
    files = write_run(tmp_path, master, {"dry": x, "air": x * 2}, parts)
    assert files == ["master.wav", "probe.air.wav", "probe.dry.wav", "run.json"]
    run = json.loads((tmp_path / "run.json").read_text("utf-8"))
    assert run["platform"]["machine"]
    assert run["plugin_config"]["OPCODE7DIR64"] == hashlib.sha256(b"plugins").hexdigest()
    for key, value in parts.items():
        assert run[key] == value
    assert [item["path"] for item in run["outputs"]] == files[:-1]
    for info, expected in zip(run["outputs"], [master, x * 2, x], strict=True):
        path = tmp_path / info["path"]
        assert info["size"] == path.stat().st_size
        assert info["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert sf.info(path).subtype == "FLOAT"
        actual, rate = sf.read(path, dtype="float32")
        assert rate == 48000
        np.testing.assert_array_equal(actual, expected)

    data, issues = analyze(tmp_path / "master.wav")
    assert data == dict(audio=dict(sample_rate=48000, channels=2, frames=5), metrics=metrics)
    assert issues == warnings
    assert [item["code"] for item in issues] == ["PEAK_OVER_0DBFS", "TAIL_ACTIVE"]
    assert metrics["peak"] == pytest.approx(1.2, abs=1e-6)
    assert metrics["rms"] > 0
    assert metrics["over_full_scale_samples"] == 4


def test_probe_filenames_cannot_contain_paths(tmp_path):
    samples = np.zeros(1, dtype=np.float32)
    with pytest.raises(Failure) as caught:
        write_run(tmp_path, samples, {"x/../../other": samples}, {})
    assert caught.value.error["code"] == "PATH_INVALID"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("subtype", ["PCM_16", "PCM_24"])
@pytest.mark.parametrize("rate", [8000, 192000])
def test_pcm_decoding(tmp_path, rate, subtype):
    path = tmp_path / "测试 wav.wav"
    sf.write(path, [-1.0, 0.5, 0.5], rate, subtype=subtype)
    data, _ = analyze(path)
    assert data["audio"] == dict(sample_rate=rate, channels=1, frames=3)
    assert data["metrics"]["peak"] == 1
    assert data["metrics"]["rms"] == pytest.approx(0.5**0.5)


@pytest.mark.parametrize(
    "frames,rate,channels,subtype",
    [
        (0, 8000, 1, "FLOAT"),
        (480001, 8000, 1, "PCM_16"),
        (1, 7999, 1, "FLOAT"),
        (1, 192001, 1, "FLOAT"),
        (1, 48000, 3, "FLOAT"),
        (1, 48000, 1, "DOUBLE"),
        (1, 48000, 1, "PCM_32"),
    ],
)
def test_reject_unsupported_metadata_before_decode(
    tmp_path, monkeypatch, frames, rate, channels, subtype
):
    path = tmp_path / "input.wav"
    sf.write(path, np.zeros((frames, channels), dtype=np.float32), rate, subtype=subtype)
    monkeypatch.setattr(sf.SoundFile, "read", lambda *a, **kw: pytest.fail("Unexpected decode"))
    with pytest.raises(Failure) as caught:
        analyze(path)
    assert caught.value.status == 3
    assert caught.value.error["code"] == "AUDIO_FORMAT"


def test_truncated_and_nonfinite_wav(tmp_path):
    path = tmp_path / "bad.wav"
    sf.write(path, [0.0, np.inf], 48000, subtype="FLOAT")
    with pytest.raises(Failure) as caught:
        analyze(path)
    assert caught.value.error["code"] == "NONFINITE"
    assert caught.value.error["context"] == dict(frame=1, channel=0)
    # libsndfile alone would report the one surviving frame as a successful decode.
    path.write_bytes(path.read_bytes()[:-4])
    with pytest.raises(Failure) as caught:
        analyze(path)
    assert caught.value.error["code"] == "AUDIO_FORMAT"
