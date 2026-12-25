"""One worker per task. Process isolation protects the parent, not the machine."""

import os
import signal
import subprocess
import sys
import time
from contextlib import ExitStack, closing, suppress
from pathlib import Path
from threading import Thread

from .protocol import Failure

LOG_LIMIT = 64 * 1024
GRACE = 0.2


def _environment():
    keep = ("GGSYNTH_CSOUND_LIB", "OPCODE7DIR64", "TMP", "TEMP", "TMPDIR", "ProgramFiles")
    env = {name: os.environ[name] for name in keep if name in os.environ}
    if os.name == "nt":
        import win32api

        root = Path(win32api.GetWindowsDirectory())
        env.update(SystemRoot=str(root), WINDIR=str(root))
        paths = [str(root / "System32"), str(root)]
        if "GGSYNTH_CSOUND_LIB" not in os.environ:
            paths.extend(
                p
                for p in os.get_exec_path()
                if Path(p).is_absolute() and (Path(p) / "csound7_64.dll").is_file()
            )
    else:
        paths = ["/usr/local/bin", "/usr/bin", "/bin"]
    env.update(PATH=os.pathsep.join(paths), OPENBLAS_NUM_THREADS="1")
    return env


def _drain(fd, tail):
    with os.fdopen(fd, "rb", buffering=0) as pipe:
        while chunk := pipe.read(LOG_LIMIT):
            tail.extend(chunk)
            del tail[:-LOG_LIMIT]


def _text(tail):
    # Replacing malformed UTF-8 can itself exceed the byte limit.
    text = tail.decode("utf-8", "replace")
    return text.encode("utf-8")[-LOG_LIMIT:].decode("utf-8", "ignore")


def _posix(argv, cwd, env, streams, deadline):
    stdin, stdout, stderr = streams
    with subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=stdin, stdout=stdout, stderr=stderr, start_new_session=True
    ) as worker:
        try:
            return worker.wait(timeout=deadline - time.monotonic())
        finally:
            # A crashed (or successful) leader can leave children holding the log pipes.
            with suppress(ProcessLookupError):
                os.killpg(worker.pid, signal.SIGTERM)
                until = time.monotonic() + GRACE
                while time.monotonic() < until:
                    worker.poll()
                    os.killpg(worker.pid, 0)
                    time.sleep(0.01)
                os.killpg(worker.pid, signal.SIGKILL)


def _windows(argv, cwd, env, streams, deadline):
    import _winapi
    import msvcrt

    import pywintypes
    import win32api
    import win32con
    import win32event
    import win32job
    import win32process

    try:
        with closing(win32job.CreateJobObject(None, "")) as job:
            kind = win32job.JobObjectExtendedLimitInformation
            limits = win32job.QueryInformationJobObject(job, kind)
            limits["BasicLimitInformation"]["LimitFlags"] |= (
                win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            )
            win32job.SetInformationJobObject(job, kind, limits)

            # Popen closes the primary thread handle, which we need for ResumeThread.
            # Restrict inherited handles to the three redirected streams, as Popen does.
            handles = [msvcrt.get_osfhandle(s.fileno()) for s in streams]
            startup = subprocess.STARTUPINFO(
                dwFlags=win32con.STARTF_USESTDHANDLES | win32con.STARTF_USESHOWWINDOW,
                wShowWindow=win32con.SW_HIDE,
                hStdInput=handles[0],
                hStdOutput=handles[1],
                hStdError=handles[2],
                lpAttributeList={"handle_list": handles},
            )
            flags = win32con.CREATE_SUSPENDED | win32con.CREATE_NEW_PROCESS_GROUP
            with ExitStack() as pending:
                for handle in handles:
                    os.set_handle_inheritable(handle, True)
                    pending.callback(os.set_handle_inheritable, handle, False)
                proc, thread, pid, _ = _winapi.CreateProcess(
                    argv[0],
                    subprocess.list2cmdline(argv),
                    None,
                    None,
                    True,
                    flags,
                    env,
                    str(cwd),
                    startup,
                )

            with closing(pywintypes.HANDLE(proc)), closing(pywintypes.HANDLE(thread)):
                try:
                    win32job.AssignProcessToJobObject(job, proc)
                except BaseException:
                    win32api.TerminateProcess(proc, 1)
                    win32event.WaitForSingleObject(proc, win32event.INFINITE)
                    raise
                try:
                    win32process.ResumeThread(thread)
                    while (left := deadline - time.monotonic()) > 0:
                        # Check for Python interrupts even during long renders.
                        wait = win32event.WaitForSingleObject(proc, min(50, int(left * 1000)))
                        if wait == win32event.WAIT_OBJECT_0:
                            return win32process.GetExitCodeProcess(proc)
                    raise subprocess.TimeoutExpired(argv, 0)
                finally:
                    kind = win32job.JobObjectBasicAccountingInformation
                    if win32job.QueryInformationJobObject(job, kind)["ActiveProcesses"]:
                        with suppress(pywintypes.error):
                            win32api.GenerateConsoleCtrlEvent(win32con.CTRL_BREAK_EVENT, pid)
                        until = time.monotonic() + GRACE
                        while win32job.QueryInformationJobObject(job, kind)["ActiveProcesses"]:
                            if time.monotonic() >= until:
                                win32job.TerminateJobObject(job, 1)
                                break
                            time.sleep(0.01)
                        win32event.WaitForSingleObject(proc, win32event.INFINITE)
    except pywintypes.error as exc:
        raise OSError(str(exc)) from exc


def _run(argv: list[str], cwd: Path, timeout: int) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    tails = {"stdout": bytearray(), "stderr": bytearray()}
    run = _windows if os.name == "nt" else _posix
    try:
        # Join readers only after both parent and child writers have closed.
        with ExitStack() as readers, ExitStack() as writers:
            streams = [writers.enter_context(open(os.devnull, "rb"))]
            for tail in tails.values():
                r, w = os.pipe()
                streams.append(writers.enter_context(os.fdopen(w, "wb", buffering=0)))
                reader = Thread(target=_drain, args=(r, tail), daemon=True)
                reader.start()
                readers.callback(reader.join, 1)
            status = run(argv, cwd, _environment(), streams, deadline)
    except subprocess.TimeoutExpired:
        status = None
    except OSError as exc:
        raise Failure(6, "IO_ERROR", "worker", str(exc)) from exc

    logs = {key: _text(tail) for key, tail in tails.items()}
    if status is None:
        raise Failure(6, "TIMEOUT", "worker", "Worker timed out", timeout_s=timeout, **logs)
    if status:
        raise Failure(
            6, "WORKER_CRASH", "worker", "Worker exited abnormally", return_code=status, **logs
        )
    return logs


def execute(request_path: Path, result_path: Path, cwd: Path, timeout: int) -> dict[str, str]:
    return _run(
        [sys.executable, "-I", "-m", "ggsynth_cli.worker", str(request_path), str(result_path)],
        cwd,
        timeout,
    )
