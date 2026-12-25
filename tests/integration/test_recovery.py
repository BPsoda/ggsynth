"""A13. Inject faults at the worker boundary and exercise real CLI cleanup."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
import soundfile as sf

from ggsynth_cli import cli, process


@pytest.fixture
def render(tmp_path, capsysbinary):
    source, target = tmp_path / "ping", tmp_path / "take"
    assert cli.main(["init", str(source), "--json"]) == 0
    capsysbinary.readouterr()

    def call(expected=None, timeout=30):
        args = ["render", str(source), "-o", str(target), "--timeout-s", str(timeout), "--json"]
        status = cli.main(args)
        stdout = capsysbinary.readouterr().out
        assert stdout.count(b"\n") == 1 and stdout.endswith(b"\n")
        reply = json.loads(stdout.decode("utf-8"), parse_constant=pytest.fail)
        assert reply["command"] == "render" and reply["schema_version"] == 1
        if expected is None:
            assert status == 0 and reply["ok"] and not reply["errors"], reply
            assert sf.info(target / "master.wav").frames == 16800
            return
        assert status == 6 and not reply["ok"] and reply["data"] is None, reply
        (error,) = reply["errors"]
        assert error["stage"] == "worker" and error["code"] == expected, error
        assert list(tmp_path.iterdir()) == [source]
        return error["context"]

    return call


FAULTY_WORKER = """
import json, os, sys, time
from pathlib import Path
fault, request, result = sys.argv[1:]
out = Path(json.loads(Path(request).read_bytes())["output"])
(out / "master.wav").write_bytes(b"partial")
os.write(1, b'{"ok":true}\\n')
if fault == "timeout":
    time.sleep(30)
if fault == "crash":
    os._exit(17)
if fault == "flood":
    for _ in range(512):
        os.write(1, b"a" * 4096)
        os.write(2, b"b" * 4096)
    os._exit(18)
if fault == "malformed":
    Path(result).write_bytes(b"{")
"""


@pytest.mark.parametrize(
    "fault,code",
    [
        ("timeout", "TIMEOUT"),
        ("crash", "WORKER_CRASH"),
        ("flood", "WORKER_CRASH"),
        ("missing", "WORKER_PROTOCOL"),
        ("malformed", "WORKER_PROTOCOL"),
    ],
)
def test_a13_worker_failure_and_retry(render, monkeypatch, fault, code):
    run = process._run
    temporary = []

    def substitute(argv, cwd, timeout):
        temporary.append(cwd)
        return run([sys.executable, "-I", "-c", FAULTY_WORKER, fault, *argv[-2:]], cwd, timeout)

    with monkeypatch.context() as patch:
        patch.setattr(process, "_run", substitute)
        context = render(code, timeout=1 if fault == "timeout" else 30)
    assert len(temporary) == 1 and not temporary[0].parent.exists()
    if fault == "flood":
        assert context["stdout"] == "a" * (64 * 1024)
        assert context["stderr"] == "b" * (64 * 1024)
    # Reuse the exact same parent process and target with a fresh, real worker.
    render()


@pytest.mark.parametrize(
    "fault",
    [
        "version",
        "boolean_version",
        "boolean_status",
        "command",
        "frames",
        "nonfinite",
        "extra_file",
        "wrong_type",
        "escape",
        "bad_digest",
        "short_wav",
    ],
)
def test_a13_reject_corrupt_result(render, monkeypatch, fault):
    run = process._run

    def corrupt(argv, cwd, timeout):
        logs = run(argv, cwd, timeout)
        request, result = map(Path, argv[-2:])
        out = Path(json.loads(request.read_bytes())["output"])
        wav = out / "master.wav"
        record = out / "run.json"
        response = json.loads(result.read_bytes())
        assert response["ok"], response
        if fault == "version":
            response["schema_version"] = 2
        elif fault == "boolean_version":
            response["schema_version"] = True
        elif fault == "boolean_status":
            response["status"] = False
        elif fault == "command":
            response["command"] = "inspect"
        elif fault == "frames":
            response["data"]["frames"] -= 1
        elif fault == "nonfinite":
            response["data"]["metrics"]["peak"] = float("inf")
        elif fault == "extra_file":
            (out / "unexpected.txt").touch()
        elif fault == "wrong_type":
            wav.unlink()
            wav.mkdir()
        elif fault == "escape":
            response["data"]["files"] = ["../master.wav", "run.json"]
        elif fault == "bad_digest":
            contents = bytearray(wav.read_bytes())
            contents[-1] ^= 1
            wav.write_bytes(contents)
        elif fault == "short_wav":
            # Even a correct hash cannot make a truncated render publishable.
            with sf.SoundFile(wav, "r+") as file:
                file.truncate(file.frames - 1)
            meta = json.loads(record.read_bytes())
            meta["outputs"][0].update(
                size=wav.stat().st_size, sha256=hashlib.sha256(wav.read_bytes()).hexdigest()
            )
            record.write_text(json.dumps(meta), encoding="utf-8")
        result.write_text(json.dumps(response), encoding="utf-8")
        return logs

    monkeypatch.setattr(process, "_run", corrupt)
    render("WORKER_PROTOCOL")
