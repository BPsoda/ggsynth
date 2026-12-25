"""Exercise the actual worker process boundary without loading Csound."""

import json
import os
import subprocess
import sys
import time

import pytest

from ggsynth_cli import process
from ggsynth_cli.protocol import Failure


def run_python(cwd, code, timeout=5):
    return process._run([sys.executable, "-I", "-c", code], cwd, timeout)


def test_execute_argv(monkeypatch, tmp_path):
    req, res = tmp_path / "in.json", tmp_path / "out.json"
    monkeypatch.setattr(process, "_run", lambda *args: args)
    assert process.execute(req, res, tmp_path, 20) == (
        [sys.executable, "-I", "-m", "ggsynth_cli.worker", str(req), str(res)],
        tmp_path,
        20,
    )


def test_isolated_environment(tmp_path, monkeypatch):
    root = tmp_path / "中文 space & (test)"
    root.mkdir()
    monkeypatch.setenv("TEST_SECRET", "private")
    monkeypatch.setenv("PYTHONPATH", str(root))
    lib = str(tmp_path / "lib test")
    plugins = str(tmp_path / "plugins")
    monkeypatch.setenv("GGSYNTH_CSOUND_LIB", lib)
    monkeypatch.setenv("OPCODE7DIR64", plugins)
    logs = run_python(
        root,
        """
import os, sys, json
assert not sys.stdin.read()
assert sys.flags.isolated and "" not in sys.path
assert "TEST_SECRET" not in os.environ and "PYTHONPATH" not in os.environ
print(json.dumps([os.getcwd(), os.environ["GGSYNTH_CSOUND_LIB"], os.environ["OPCODE7DIR64"]]))
""",
    )
    assert json.loads(logs["stdout"]) == [str(root), lib, plugins]
    assert logs["stderr"] == ""


def test_log_flood_and_crash(tmp_path):
    with pytest.raises(Failure) as raised:
        run_python(
            tmp_path,
            """
import os
for _ in range(512):
    os.write(1, b"x" * 4096)
    os.write(2, b"y" * 4096)
os.write(1, b"out")
os.write(2, b"err")
os._exit(17)
""",
        )
    assert raised.value.status == 6
    assert raised.value.error["code"] == "WORKER_CRASH"
    context = raised.value.error["context"]
    assert context["return_code"] == 17
    assert context["stdout"] == "x" * (process.LOG_LIMIT - 3) + "out"
    assert context["stderr"] == "y" * (process.LOG_LIMIT - 3) + "err"


def test_non_utf8_output_stays_bounded(tmp_path):
    logs = run_python(tmp_path, 'import os; os.write(1, bytes([255]) * 70000 + b"end")')
    assert logs["stdout"].endswith("\ufffdend")
    assert len(logs["stdout"].encode()) <= process.LOG_LIMIT


def running(pid):
    if os.name == "nt":
        import pywintypes
        import win32api
        import win32con
        import win32event

        try:
            handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
        except pywintypes.error as exc:
            if exc.winerror == 87:  # ERROR_INVALID_PARAMETER for an expired PID
                return False
            raise
        try:
            return win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT
        finally:
            handle.Close()
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("mode", ["timeout", "crash", "interrupt"])
def test_child_tree_cleanup(tmp_path, mode, monkeypatch):
    ready = tmp_path / "child.pid"
    descendant = """
import os, signal, time
from pathlib import Path
signal.signal(signal.SIGBREAK if os.name == "nt" else signal.SIGTERM, signal.SIG_IGN)
Path("child.pid").write_text(str(os.getpid()))
time.sleep(30)
"""
    code = f"""
import os, sys, subprocess, time
from pathlib import Path
subprocess.Popen([sys.executable, "-I", "-c", {descendant!r}])
while not Path("child.pid").exists():
    time.sleep(0.005)
os.write(2, b"ready")
if {mode!r} == "crash":
    os._exit(7)
time.sleep(30)
"""
    if mode == "interrupt":
        module, method = subprocess.Popen, "wait"
        if os.name == "nt":
            import win32event

            module, method = win32event, "WaitForSingleObject"
        original = getattr(module, method)

        def interrupt_once(*args, **kwargs):
            monkeypatch.setattr(module, method, original)
            for _ in range(300):
                if ready.exists():
                    raise KeyboardInterrupt
                time.sleep(0.01)
            pytest.fail("worker child was not ready")

        monkeypatch.setattr(module, method, interrupt_once)
        with pytest.raises(KeyboardInterrupt):
            run_python(tmp_path, code)
    else:
        with pytest.raises(Failure) as raised:
            run_python(tmp_path, code, timeout=1)
        assert raised.value.error["code"] == {"timeout": "TIMEOUT", "crash": "WORKER_CRASH"}[mode]
        assert raised.value.error["context"]["stderr"].startswith("ready")
    pid = int(ready.read_text())
    for _ in range(100):
        if not running(pid):
            return
        time.sleep(0.01)
    pytest.fail(f"worker descendant {pid} survived {mode}")
