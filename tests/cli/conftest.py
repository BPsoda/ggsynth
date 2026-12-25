"""Black-box tests against the installed console script."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

CLI = Path(sys.executable).with_name("ggsynth.exe" if os.name == "nt" else "ggsynth")
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture
def invoke(tmp_path):
    def call(*args, status=0, code=None, env=None, cwd=tmp_path):
        result = subprocess.run(
            [CLI, *map(str, args), "--json"],
            cwd=cwd,
            env={**os.environ, **(env or {})},
            capture_output=True,
            timeout=90,
        )
        stdout = result.stdout.decode("utf-8")
        assert stdout.count("\n") == 1 and stdout.endswith("\n"), (result, stdout)
        reply = json.loads(stdout, parse_constant=pytest.fail)
        assert result.returncode == status, (stdout, result.stderr)
        assert set(reply) == {"schema_version", "command", "ok", "data", "warnings", "errors"}
        assert reply["command"] == args[0] and reply["schema_version"] == 1
        assert reply["ok"] is (status == 0)
        for issue in reply["warnings"] + reply["errors"]:
            assert {"code", "message", "stage", "context"} <= issue.keys()
        if status:
            assert reply["data"] is None and reply["errors"]
            if code:
                assert reply["errors"][0]["code"] == code, reply
        else:
            assert reply["data"] and not reply["errors"]
        return reply

    return call


@pytest.fixture
def ping(invoke, tmp_path):
    result = invoke("init", "ping")["data"]
    assert result["files"] == ["events.sco", "main.orc", "patch.toml"]
    assert Path(result["patch_dir"]) == tmp_path / "ping"
    return tmp_path / "ping"
