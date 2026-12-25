"""End-to-end acceptance, including the literal quickstart from the spec."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import numpy as np
import pytest
import soundfile as sf


def _quickstart(root, cli):
    doc = (Path(__file__).resolve().parents[2] / "docs/Synth-CLI-MVP.md").read_text(encoding="utf8")
    script = doc.split("## 2. Agent", 1)[1].split("```shell", 1)[1].split("```", 1)[0]
    results = []
    for line in script.strip().splitlines():
        exe, *args = shlex.split(line)
        assert exe == "ggsynth"
        process = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=90)
        assert process.returncode == 0, (line, process.stdout, process.stderr)
        stdout = process.stdout.decode("utf-8")
        assert stdout.count("\n") == 1 and stdout.endswith("\n")
        data = json.loads(stdout, parse_constant=pytest.fail)
        assert data["ok"] and data["command"] == args[0] and not data["errors"]
        results.append(data["data"])
    assert len(results) == 7
    return results


def test_a01_a11_quickstart_and_replay(tmp_path):
    cli = Path(sys.executable).with_name("ggsynth.exe" if os.name == "nt" else "ggsynth")
    _, info, _, render, analysis, sweep, chosen = _quickstart(tmp_path, cli)
    assert render["metrics"] == analysis["metrics"]
    trials = tmp_path / "trials"
    assert sweep["output_dir"] == str(trials) and sweep["vary"] == "freq"
    record = json.loads((trials / "sweep.json").read_bytes())
    assert record["overrides"] == {"level": 0.4}
    assert record["patch_hash"] == info["patch_hash"] == chosen["patch_hash"]
    assert record["candidates"] == sweep["candidates"]
    assert record["grid"]["values"] == [110, 220, 440, 880, 1760]
    assert len(sweep["candidates"]) == 5
    for i, candidate in enumerate(sweep["candidates"]):
        assert candidate["index"] == i and candidate["path"] == f"{i:03}"
        assert candidate["value"] == record["grid"]["values"][i]
        run = json.loads((trials / candidate["path"] / "run.json").read_bytes())
        assert run["patch_hash"] == info["patch_hash"]
        assert candidate["metrics"] == run["metrics"] and candidate["warnings"] == run["warnings"]
        assert run["resolved_params"] == {"freq": candidate["value"], "level": 0.4}
    np.testing.assert_array_equal(
        sf.read(trials / "003/master.wav")[0], sf.read(tmp_path / "chosen/master.wav")[0]
    )


@pytest.mark.parametrize(
    "args,status,code",
    [
        (["--vary", "freq", "--steps", 1], 2, "USAGE"),
        (["--vary", "freq", "--steps", 33], 2, "USAGE"),
        (["--vary", "freq", "--steps", 3, "--set", "freq=440"], 2, "USAGE"),
        (["--vary", "freq", "--vary", "level", "--steps", 3], 2, "USAGE"),
        (["--vary", "unknown", "--steps", 3], 3, "PARAM_UNKNOWN"),
        (["--vary", "level", "--steps", 3], 3, "PARAM_NOT_SEARCHABLE"),
        (["--vary", "freq", "--steps", 3, "--set", "level=9"], 3, "PARAM_RANGE"),
    ],
)
def test_invalid_sweeps(invoke, ping, args, status, code):
    manifest = ping / "patch.toml"
    manifest.write_text(
        manifest.read_text().replace("searchable = true", "searchable = false"), encoding="utf-8"
    )
    invoke("sweep", ping, *args, "-o", "bad", status=status, code=code)
    assert list(ping.parent.iterdir()) == [ping]


def test_a13_mid_sweep_rollback(invoke, ping):
    orc = ping / "main.orc"
    orc.write_text(
        orc.read_text().replace(
            "out aDry", "out aDry * abs(kLevel - 0.5) + aEnv * abs(kLevel - 0.5)"
        ),
        encoding="utf-8",
    )
    args = ("sweep", ping, "--vary", "level", "--steps", 3, "-o", "batch")
    result = invoke(*args, "--strict", status=5, code="STRICT_FAILED")
    context = result["errors"][0]["context"]
    assert context["index"] == 1 and context["value"] == 0.5
    assert result["warnings"][0]["code"] == "SILENT"
    assert list(ping.parent.iterdir()) == [ping]
    candidates = invoke(*args)["data"]["candidates"]
    assert [c["value"] for c in candidates] == [0, 0.5, 1]
    assert candidates[1]["warnings"][0]["code"] == "SILENT"


def test_a15_remaining_commands_without_library(invoke, ping):
    missing = {"GGSYNTH_CSOUND_LIB": str(ping.parent / "absent")}
    invoke("check", ping, env=missing, status=4, code="ENGINE_MISSING")
    invoke(
        "sweep",
        ping,
        "--vary",
        "freq",
        "--steps",
        2,
        "-o",
        "out",
        env=missing,
        status=4,
        code="ENGINE_MISSING",
    )
    assert list(ping.parent.iterdir()) == [ping]


def test_integer_grid(invoke, ping):
    orc = ping / "main.orc"
    orc.write_bytes(b'chn_k "steps", 1, 1, 0, -2, 1\n' + orc.read_bytes())
    args = ("sweep", ping, "--vary", "steps", "--duration-ms", "4", "-o", "batch")
    invoke(*args, "--steps", 5, status=3, code="GRID_INVALID")
    candidates = invoke(*args, "--steps", 3)["data"]["candidates"]
    assert [c["value"] for c in candidates] == [-2, 0, 1]
    for c in candidates:
        assert sf.info(ping.parent / "batch" / c["path"] / "master.wav").frames == 192
