import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf


def test_a02_interface(invoke, ping):
    data = invoke("inspect", "ping")["data"]
    assert data["name"] == "ping" and data["duration_ms"] == 350
    assert data["engine"] == {"version": 7000, "sample_bytes": 8}
    assert data["audio"] == dict(channels=1, sample_rate=48000, zero_dbfs=1, ksmps=64, frames=16800)
    assert data["probes"] == {"dry": "probe.dry"}
    assert data["parameters"] == {
        "freq": dict(
            kind="exponential",
            default=440,
            min=110,
            max=1760,
            unit="Hz",
            searchable=True,
            description="Oscillator frequency",
        ),
        "level": dict(
            kind="linear",
            default=0.5,
            min=0,
            max=1,
            unit="linear",
            searchable=True,
            description="Peak amplitude before output",
        ),
    }


def test_a03_a16_defaults_probe_and_reanalysis(invoke, ping, tmp_path):
    data = invoke("render", ping, "--probe", "dry", "-o", "take")["data"]
    output = Path(data["output_dir"])
    assert output == tmp_path / "take"
    assert data["files"] == ["master.wav", "probe.dry.wav", "run.json"]
    assert data["resolved_params"] == {"freq": 440, "level": 0.5}
    record = json.loads((output / "run.json").read_bytes())
    assert record["frames"] == data["frames"] == 16800
    assert record["patch_hash"] == data["patch_hash"]
    assert len(record["outputs"]) == 2 and len(record["inputs"]) == 3
    for meta in record["outputs"]:
        wav = output / meta["path"]
        assert hashlib.sha256(wav.read_bytes()).hexdigest() == meta["sha256"]
        info = sf.info(wav)
        assert (info.frames, info.samplerate, info.channels, info.subtype) == (
            16800,
            48000,
            1,
            "FLOAT",
        )
    master = sf.read(output / "master.wav")[0]
    assert 0.499 <= np.abs(master).max() <= 0.501
    np.testing.assert_array_equal(master, sf.read(output / "probe.dry.wav")[0])
    metrics = invoke("analyze", "take/master.wav")["data"]["metrics"]
    assert metrics == data["metrics"] == record["metrics"]
    invoke("render", ping, "-o", "plain")
    np.testing.assert_array_equal(master, sf.read(tmp_path / "plain/master.wav")[0])
    invoke("render", ping, "--probe", "wet", "-o", "bad", status=3, code="PROBE_UNKNOWN")
    assert not (tmp_path / "bad").exists()


def test_a04_overrides(invoke, ping, tmp_path):
    before = {p: p.read_bytes() for p in ping.iterdir()}
    invoke("render", ping, "--set", "freq=6.6e2", "--set", "level=.25", "-o", "take")
    samples, sr = sf.read(tmp_path / "take/master.wav")
    assert np.max(np.abs(samples)) == pytest.approx(0.25, abs=0.001)
    segment = samples[1920:9600]
    bins = np.fft.rfftfreq(48000, 1 / sr)
    freq = bins[np.argmax(abs(np.fft.rfft(segment, n=48000)))]
    assert abs(freq - 660) < 5
    assert {p: p.read_bytes() for p in ping.iterdir()} == before


@pytest.mark.parametrize("ms,frames", [(1, 48), (4, 192), (350, 16800), (60000, 2880000)])
def test_a05_lengths(invoke, ping, tmp_path, ms, frames):
    data = invoke("render", ping, "--duration-ms", ms, "--probe", "dry", "-o", "take")["data"]
    assert data["frames"] == frames
    for name in ("master.wav", "probe.dry.wav"):
        assert sf.info(tmp_path / "take" / name).frames == frames


@pytest.mark.parametrize(
    "args,status,code",
    [
        (["--set", "freq=2000"], 3, "PARAM_RANGE"),
        (["--set", "Freq=440"], 3, "PARAM_UNKNOWN"),
        (["--set", "freq=440", "--set", "freq=660"], 2, "USAGE"),
        (["--set", "level=NaN"], 3, "PARAM_TYPE"),
        (["--set", "voices=1.5"], 3, "PARAM_TYPE"),
        (["--probe", "dry", "--probe", "dry"], 2, "USAGE"),
        (["--duration-ms", "60001"], 2, "USAGE"),
        (["--timeout-s", "0"], 2, "USAGE"),
    ],
)
def test_a06_errors(invoke, ping, tmp_path, args, status, code):
    orc = ping / "main.orc"
    orc.write_bytes(b'chn_k "voices", 1, 1, 2, 1, 8\n' + orc.read_bytes())
    invoke("render", ping, "-o", "bad", *args, status=status, code=code)
    assert list(tmp_path.iterdir()) == [ping]


def test_a15_engine_independence(invoke, tmp_path):
    missing = {"GGSYNTH_CSOUND_LIB": str(tmp_path / "absent")}
    invoke("init", "ping", env=missing)
    wave = tmp_path / "input.wav"
    sf.write(wave, np.ones(128), 8000)
    invoke("analyze", wave, env=missing)
    invoke("inspect", "ping", status=4, code="ENGINE_MISSING", env=missing)
    invoke("render", "ping", "-o", "bad", status=4, code="ENGINE_MISSING", env=missing)
    # A real system library without Csound symbols must fail before any render API is called.
    other = (
        Path(os.environ["SystemRoot"], "System32", "kernel32.dll")
        if os.name == "nt"
        else Path("/lib/x86_64-linux-gnu/libc.so.6")
    )
    invoke(
        "inspect", "ping", status=4, code="ABI_UNSUPPORTED", env={"GGSYNTH_CSOUND_LIB": str(other)}
    )
    assert not (tmp_path / "bad").exists()
