import json

import numpy as np
import pytest
import soundfile as sf


def test_check_memory_only(invoke, ping, tmp_path):
    result = invoke("check", ping, "--set", "freq=660", "--duration-ms", 100)
    assert list(tmp_path.iterdir()) == [ping]
    data = result["data"]
    assert data["frames"] == 4800 and data["resolved_params"]["freq"] == 660
    assert data["checks"] == [
        {"stage": name, "status": "warning" if name == "analysis" else "ok"}
        for name in (
            "manifest",
            "compile_start",
            "config",
            "channels",
            "parameters",
            "render",
            "analysis",
        )
    ]
    assert [w["code"] for w in result["warnings"]] == ["TAIL_ACTIVE"]
    assert (
        data["metrics"]
        == invoke("render", ping, "--duration-ms", 100, "--set", "freq=660", "-o", "take")["data"][
            "metrics"
        ]
    )


def test_a07_silence_strict(invoke, ping, tmp_path):
    base = [ping, "--set", "level=0"]
    for cmd in ("check", "render"):
        args = [] if cmd == "check" else ["-o", "ok"]
        result = invoke(cmd, *base, *args)
        assert [w["code"] for w in result["warnings"]] == ["SILENT"]
        metrics = result["data"]["metrics"]
        for key in ["peak_dbfs", "rms_dbfs", "tail_rms_dbfs", "spectral_centroid_hz"]:
            assert metrics[key] is None
        assert metrics["peak"] == metrics["rms"] == 0
        args = [] if cmd == "check" else ["-o", "bad"]
        failed = invoke(cmd, *base, *args, "--strict", status=5, code="STRICT_FAILED")
        assert failed["warnings"] == result["warnings"]
    assert not (tmp_path / "bad").exists()


def test_a08_opposite_stereo(invoke, tmp_path):
    samples = np.tile([1.2, -1.2], (5000, 1))
    sf.write(tmp_path / "loud.wav", samples, 44100, subtype="FLOAT")
    result = invoke("analyze", "loud.wav")
    metrics = result["data"]["metrics"]
    assert metrics["peak"] == pytest.approx(1.2, abs=1e-6)
    assert metrics["rms"] == pytest.approx(1.2, abs=1e-6)
    assert metrics["over_full_scale_samples"] == 10000
    assert [w["code"] for w in result["warnings"]] == ["PEAK_OVER_0DBFS", "TAIL_ACTIVE"]


def test_stereo_spout_and_unclipped_probe(invoke, ping, tmp_path):
    path = ping / "main.orc"
    path.write_text(
        path.read_text()
        .replace("nchnls = 1", "nchnls = 2")
        .replace("chnset aDry", "chnset 5*aDry")
        .replace("out aDry", "outs 3*aDry, -3*aDry"),
        encoding="utf-8",
    )
    result = invoke("render", ping, "--probe", "dry", "-o", "loud")
    assert result["data"]["metrics"]["peak"] == pytest.approx(1.5, abs=1e-3)
    assert result["warnings"][0]["code"] == "PEAK_OVER_0DBFS"
    stereo = sf.read(tmp_path / "loud/master.wav")[0]
    np.testing.assert_array_equal(stereo[:, 0], -stereo[:, 1])
    assert sf.read(tmp_path / "loud/probe.dry.wav")[0].max() == pytest.approx(2.5, abs=1e-3)
    path.write_text(path.read_text().replace("3*aDry", "aDry"), encoding="utf-8")
    assert not invoke("render", ping, "--probe", "dry", "--strict", "-o", "ok")["warnings"]


@pytest.mark.parametrize(
    "old,new,status,code,stage",
    [
        ("poscil", "BADOP", 4, "COMPILE_FAILED", "compile"),
        ("sr =", '#include "modules/missing.udo"\nsr =', 4, "COMPILE_FAILED", "compile"),
        ("instr 1", "instr 1\n  exitnow", 5, "EARLY_END", "render"),
        ("out aDry", "out aDry * sqrt(-1)", 5, "NONFINITE", "render"),
        ("sr = 48000", "sr = 44100", 4, "ENGINE_CONFIG", "config"),
    ],
)
def test_a09_diagnostics(invoke, ping, tmp_path, old, new, status, code, stage):
    path = ping / "main.orc"
    path.write_text(path.read_text().replace(old, new), encoding="utf-8")
    result = invoke("check", ping, status=status, code=code)
    err = result["errors"][0]
    assert err["stage"] == stage
    ctx = err["context"]
    assert ctx["checks"][-1] == dict(stage=stage, status="failed")
    if stage == "compile":
        assert "BADOP" in ctx["native_log"] or "missing.udo" in ctx["native_log"]
        if new == "BADOP":
            assert ctx["line"] == 13 and ctx["column"] == 8
    elif code == "NONFINITE":
        assert ctx["signal"] == "master" and ctx["frame"] == 0
    elif code == "EARLY_END":
        assert ctx["block"] == 0 and ctx["return_code"] > 0
    invoke("render", ping, "-o", "bad", status=status, code=code)
    assert list(tmp_path.iterdir()) == [ping]


def test_a09_error_message_with_success_code(invoke, ping):
    (ping / "events.sco").write_text("i 23 0 0.1\n", encoding="utf-8")
    result = invoke("check", ping, status=5, code="RENDER_FAILED")
    context = result["errors"][0]["context"]
    assert context["return_code"] == 0 and "undefined" in context["native_log"]


def test_no_engine_discovery_inside_source(invoke, ping):
    local = ping / "lib"
    local.write_bytes(b"placeholder")
    invoke("check", ping, env={"GGSYNTH_CSOUND_LIB": str(local)}, status=4, code="ENGINE_MISSING")
    invoke("check", ping, env={"OPCODE7DIR64": str(ping)}, status=4, code="ENGINE_MISSING")


def test_failure_stops_at_manifest(invoke, ping):
    (ping / "patch.toml").write_bytes(b"unknown=1")
    error = invoke(
        "check", ping, status=3, code="MANIFEST_INVALID", env={"GGSYNTH_CSOUND_LIB": "absent"}
    )["errors"][0]
    assert error["context"]["checks"] == [dict(stage="manifest", status="failed")]
    assert json.dumps(error, allow_nan=False)
