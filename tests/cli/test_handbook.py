"""Run the public tutorials from their actual snippets against the installed wheel."""

import json
import re
import shlex
import shutil
import subprocess

import numpy as np
import pytest
import soundfile as sf

from conftest import CLI, EXAMPLES


def test_manual_and_score_edit(tmp_path):
    shutil.copytree(EXAMPLES, tmp_path / "examples")
    html = (EXAMPLES.parent / "website/index.html").read_text(encoding="utf-8")
    for block in re.findall(r"<pre[^>]*><code>(.*?)</code></pre>", html, re.S):
        if block.startswith("i 1 "):
            (tmp_path / "ping/events.sco").write_text(block, encoding="utf-8")
        elif block.startswith("ggsynth "):
            for line in block.splitlines():
                exe, *args = shlex.split(line)
                assert exe == "ggsynth"
                subprocess.run(
                    [CLI, *args], check=True, cwd=tmp_path, timeout=90, capture_output=True
                )
    x, sr = sf.read(tmp_path / "doubleTap/master.wav")
    for ms in (30, 190):
        assert np.max(abs(x[ms * 48 : (ms + 10) * 48])) > 0.4
    assert sr == 48000 and not x[130 * 48 : 160 * 48].any()
    chosen = json.loads((tmp_path / "chosen/run.json").read_bytes())
    assert chosen["resolved_params"] == {"freq": 880, "level": 0.4}


def test_skill_in_a_fresh_directory(tmp_path):
    skill = (EXAMPLES.parent / "skills/ggsynth/SKILL.md").read_text(encoding="utf-8")
    for line in skill.split("```sh\n", 1)[1].split("```", 1)[0].splitlines():
        exe, *args = shlex.split(line)
        assert exe == "ggsynth"
        raw = subprocess.check_output([CLI, *args], cwd=tmp_path, timeout=90)
        response = json.loads(raw)
        assert response["ok"] and not response["warnings"]
    assert response["command"] == "analyze"
    details = response["data"]["details"]
    assert details["window_ms"] == 20 and details["peak_time_ms"] is not None
    candidate, _ = sf.read(tmp_path / "grid01/003/master.wav")
    selected, _ = sf.read(tmp_path / "take01/master.wav")
    np.testing.assert_array_equal(candidate, selected)
    assert (tmp_path / "take01/probe.dry.wav").is_file()
    assert max(abs(selected)) == pytest.approx(0.4, abs=1e-5)
