import json
from pathlib import Path
import re
import subprocess

import pytest

from conftest import CLI


@pytest.mark.parametrize(
    "args",
    [
        ["invalid"],
        ["render"],
        ["render", "ping"],
        ["inspect", "ping", "--time", "1"],
        ["init", "--unknown"],
        ["sweep", "ping", "-o", "x", "--vary", "freq"],
        ["render", "ping", "-o", "first", "-o", "second"],
    ],
)
def test_usage_json(invoke, args):
    invoke(*args, status=2, code="USAGE")


@pytest.mark.parametrize("args", [["--version"], ["--help"], ["sweep", "--help"]])
def test_help_and_version(args, tmp_path):
    plain = subprocess.check_output([CLI, *args], cwd=tmp_path)
    output = subprocess.check_output([CLI, *args, "--json"], cwd=tmp_path)
    assert json.loads(output)["data"]["text"].splitlines() == plain.decode().strip().splitlines()
    assert b"ggsynth" in plain


def test_human_inspect(ping):
    summary = subprocess.check_output([CLI, "inspect", ping])
    assert b"freq = 440 Hz" in summary and b"Probes  dry" in summary


def test_published_examples_match_package_and_protocol(invoke, ping):
    repo = Path(__file__).resolve().parents[2]
    example = repo / "examples/ping"
    assert {p.name: p.read_bytes() for p in example.iterdir()} == {
        p.name: p.read_bytes() for p in ping.iterdir()
    }
    guide = (repo / "docs/agent-quickstart.md").read_text(encoding="utf-8")
    inspect, error = map(json.loads, re.findall(r"```json\n([^`]+)```", guide))
    assert inspect == invoke("inspect", ping)
    assert error == invoke("render", ping, "--set", "freq=2000", "-o", "bad", status=3)
