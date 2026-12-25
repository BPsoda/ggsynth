"""Batch invariants that cannot be established by inspecting WAVs alone."""

import json
from pathlib import Path

from ggsynth_cli import cli, process, runner


def test_isolated_candidates_share_one_original_snapshot(tmp_path, capsysbinary, monkeypatch):
    source = tmp_path / "ping"
    runner.create(source)
    dest = tmp_path / "sweep"
    execute = process.execute
    jobs = []

    def record(request, result, cwd, timeout):
        req = json.loads(request.read_bytes())
        jobs.append((cwd, req["patch_hash"], req["command"], timeout))
        assert not (cwd / "leak").exists() and not (cwd / "later").exists()
        (cwd / "leak").touch()
        (source / "later").touch()
        assert not dest.exists()
        return execute(request, result, cwd, timeout)

    monkeypatch.setattr(process, "execute", record)
    args = [
        "sweep",
        str(source),
        "-o",
        str(dest),
        "--vary",
        "freq",
        "--steps",
        "3",
        "--timeout-s",
        "12",
        "--json",
    ]
    assert cli.main(args) == 0
    data = json.loads(capsysbinary.readouterr().out)["data"]
    assert [j[2] for j in jobs] == ["inspect", "render", "render", "render"]
    assert {j[1] for j in jobs} == {data["patch_hash"]}
    assert {j[3] for j in jobs} == {12}
    assert len({j[0] for j in jobs}) == 4 and not any(j[0].exists() for j in jobs)
    assert (dest / "sweep.json").is_file()


def test_crash_after_first_candidate(tmp_path, capsysbinary, monkeypatch):
    source = tmp_path / "ping"
    runner.create(source)
    dest = tmp_path / "batch"
    run = process._run

    def crash(argv, cwd, timeout):
        request = json.loads(Path(argv[-2]).read_bytes())
        if request["command"] == "render" and Path(request["output"]).name == "001":
            assert Path(request["output"]).with_name("000").joinpath("master.wav").is_file()
            argv = [argv[0], "-I", "-c", "import os; os._exit(22)"]
        return run(argv, cwd, timeout)

    monkeypatch.setattr(process, "_run", crash)
    args = ["sweep", str(source), "-o", str(dest), "--vary", "freq", "--steps", "3", "--json"]
    assert cli.main(args) == 6
    error = json.loads(capsysbinary.readouterr().out)["errors"][0]
    assert error["code"] == "WORKER_CRASH"
    assert error["context"]["index"] == 1 and error["context"]["value"] == 440
    assert list(tmp_path.iterdir()) == [source]
