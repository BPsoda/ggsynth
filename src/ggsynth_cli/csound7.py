"""Small synchronous double-precision binding to Csound 7.0.0 (worker only)."""

import ctypes as c
import ctypes.util
import os
import re
import sys
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .protocol import Failure

Int32, UInt32, Double, CString, CS = c.c_int32, c.c_uint32, c.c_double, c.c_char_p, c.c_void_p
Samples = c.POINTER(Double)
TYPE_MASK, INPUT, OUTPUT, CONTROL, AUDIO = 15, 16, 32, 1, 2
MSG_TYPE_MASK, MSG_ERROR = 0x7000, 0x1000


def _startup_notice(stage, message):
    # Both 7000 builds tag their banner as ERROR. The Windows audio plugin
    # also uses ERROR for its callback announcement. See integration/messages.py.
    return (stage in ("compile", "start") and message == b"using callback interface\n") or (
        stage == "start"
        and re.fullmatch(
            rb"--Csound version 7\.0 \(double samples\) [^\n]*\n\[commit: [^\n]*\]\n", message
        )
        is not None
    )


class Hints(c.Structure):
    _fields_ = [
        ("behav", Int32),
        ("dflt", Double),
        ("min", Double),
        ("max", Double),
        ("x", Int32),
        ("y", Int32),
        ("width", Int32),
        ("height", Int32),
        ("attributes", CString),
    ]


class Info(c.Structure):
    _fields_ = [("name", CString), ("type", Int32), ("hints", Hints)]


@dataclass(frozen=True)
class Channel:
    flags: int
    behavior: int
    default: float
    min: float
    max: float

    def is_type(self, kind, direction):
        return self.flags & TYPE_MASK == kind and self.flags & (INPUT | OUTPUT) == direction


def _library(source):
    excluded = [Path.cwd()]
    if source is not None:
        excluded.append(source.resolve())

    def trusted(path):
        return path.is_absolute() and not any(path.resolve().is_relative_to(p) for p in excluded)

    plugin_dirs = os.environ.get("OPCODE7DIR64")
    if plugin_dirs and not all(trusted(Path(p)) for p in plugin_dirs.split(os.pathsep)):
        raise Failure(
            4, "ENGINE_MISSING", "engine", "Use absolute plugin directories outside Patch"
        )
    explicit = os.environ.get("GGSYNTH_CSOUND_LIB")
    if explicit is not None:
        path = Path(explicit)
        if trusted(path) and path.is_file():
            return path
    elif sys.platform == "win32":
        base = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        for root in [*map(Path, os.get_exec_path()), base / "Csound7/bin"]:
            path = root / "csound7_64.dll"
            if trusted(path) and path.is_file():
                return path
    else:
        soname = ctypes.util.find_library("csound64")
        for name in (soname, "libcsound64.so.7.0", "libcsound64.so.7", "libcsound64.so"):
            if name and Path(name).name == name:
                for root in (
                    "/usr/local/lib",
                    "/usr/lib/x86_64-linux-gnu",
                    "/usr/lib64",
                    "/usr/lib",
                ):
                    path = Path(root, name)
                    if trusted(path) and path.is_file():
                        return path
    raise Failure(
        4,
        "ENGINE_MISSING",
        "engine",
        "Set GGSYNTH_CSOUND_LIB to an absolute library path",
        path=explicit,
    )


def _bind(lib):
    def declare(name, result, *args):
        fn = getattr(lib, "csound" + name)
        fn.restype, fn.argtypes = result, args
        return fn

    version = declare("GetVersion", Int32)()
    width = declare("GetSizeOfMYFLT", Int32)()
    if (version, width) != (7000, 8):
        raise Failure(
            4,
            "ABI_UNSUPPORTED",
            "engine",
            "Expected double-precision Csound 7.0.0",
            version=version,
            sample_bytes=width,
        )
    declare("Create", CS, c.c_void_p, CString)
    declare("Destroy", None, CS)
    declare("CreateMessageBuffer", None, CS, Int32)
    declare("GetMessageCnt", Int32, CS)
    declare("GetFirstMessageAttr", Int32, CS)
    declare("GetFirstMessage", CString, CS)
    declare("PopFirstMessage", None, CS)
    declare("DestroyMessageBuffer", None, CS)
    declare("SetOption", Int32, CS, CString)
    declare("CompileOrc", Int32, CS, CString, Int32)
    declare("EventString", None, CS, CString, Int32)
    declare("Start", Int32, CS)
    declare("GetSr", Double, CS)
    declare("GetKsmps", UInt32, CS)
    declare("GetChannels", UInt32, CS, Int32)
    declare("Get0dBFS", Double, CS)
    declare("ListChannels", Int32, CS, c.POINTER(c.POINTER(Info)))
    declare("DeleteChannelList", None, CS, c.POINTER(Info))
    declare("GetControlChannel", Double, CS, CString, c.POINTER(Int32))
    declare("SetControlChannel", None, CS, CString, Double)
    declare("PerformKsmps", Int32, CS)
    declare("GetSpout", Samples, CS)
    declare("GetAudioChannel", None, CS, CString, Samples)
    return dict(version=version, sample_bytes=width)


@contextmanager
def open_engine(source=None):
    path = _library(source)
    with ExitStack() as stack:
        try:
            if sys.platform == "win32":
                stack.enter_context(os.add_dll_directory(str(path.parent)))
            lib = c.CDLL(str(path))
            info = _bind(lib)
        except OSError as exc:
            raise Failure(4, "ENGINE_MISSING", "engine", str(exc), path=str(path)) from exc
        except AttributeError as exc:
            raise Failure(4, "ABI_UNSUPPORTED", "engine", str(exc)) from exc
        cs = lib.csoundCreate(None, None)
        if not cs:
            raise Failure(4, "START_FAILED", "engine", "csoundCreate returned NULL")
        stack.callback(lib.csoundDestroy, cs)
        lib.csoundCreateMessageBuffer(cs, 0)
        stack.callback(lib.csoundDestroyMessageBuffer, cs)
        yield Csound(lib, cs, info)


class Csound:
    def __init__(self, lib, cs, info):
        self.lib, self.cs, self.info = lib, cs, info
        self.log = bytearray()
        self.blocks = 0

    def _drain(self, stage, code, rc=0):
        lib, cs = self.lib, self.cs
        error = False
        while lib.csoundGetMessageCnt(cs) > 0:
            message = lib.csoundGetFirstMessage(cs) or b""
            if lib.csoundGetFirstMessageAttr(cs) & MSG_TYPE_MASK == MSG_ERROR:
                error |= not _startup_notice(stage, message)
            self.log.extend(message)
            del self.log[:-65536]
            lib.csoundPopFirstMessage(cs)
        if rc or error:
            log = (
                self.log.decode("utf-8", "replace")
                .encode("utf-8")[-65536:]
                .decode("utf-8", "ignore")
            )
            where = {}
            if stage == "compile":
                match = re.search(r", line ([0-9]+), columns? ([0-9]+)", log)
                if match:
                    where.update(line=int(match[1]), column=int(match[2]))
            raise Failure(
                5 if stage == "render" else 4,
                code,
                stage,
                f"Csound {stage} failed",
                native_log=log,
                return_code=rc,
                block=self.blocks,
                **where,
            )

    def start(self, orc: bytes, score: bytes):
        lib, cs = self.lib, self.cs
        for opt in (b"-n", b"-d", b"-m0"):
            self._drain("options", "START_FAILED", lib.csoundSetOption(cs, opt))
        self._drain("compile", "COMPILE_FAILED", lib.csoundCompileOrc(cs, orc, 0))
        lib.csoundEventString(cs, score + b"\nf 0 61\n", 0)
        self._drain("score", "START_FAILED")
        self._drain("start", "START_FAILED", lib.csoundStart(cs))

    def audio(self):
        lib, cs = self.lib, self.cs
        config = dict(
            sample_rate=lib.csoundGetSr(cs),
            ksmps=lib.csoundGetKsmps(cs),
            channels=lib.csoundGetChannels(cs, 0),
            zero_dbfs=lib.csoundGet0dBFS(cs),
        )
        self._drain("config", "ENGINE_CONFIG")
        if (
            config["sample_rate"] != 48000
            or config["ksmps"] != 64
            or config["channels"] not in (1, 2)
            or config["zero_dbfs"] != 1
        ):
            raise Failure(
                4,
                "ENGINE_CONFIG",
                "config",
                "Expected sr=48000, ksmps=64, nchnls=1 or 2 and 0dbfs=1",
                actual=str(config),
            )
        return config

    def channels(self):
        ptr = c.POINTER(Info)()
        count = self.lib.csoundListChannels(self.cs, c.byref(ptr))
        try:
            self._drain("channels", "START_FAILED", min(0, count))
            result = {}
            for i in range(count):
                item = ptr[i]
                h = item.hints
                result[item.name.decode()] = Channel(item.type, h.behav, h.dflt, h.min, h.max)
            return result
        finally:
            if ptr:
                self.lib.csoundDeleteChannelList(self.cs, ptr)

    def set_controls(self, values):
        for name, value in values.items():
            self.lib.csoundSetControlChannel(self.cs, name.encode(), value)
        self._drain("parameters", "START_FAILED")

    def control(self, name):
        err = Int32()
        value = self.lib.csoundGetControlChannel(self.cs, name.encode(), c.byref(err))
        self._drain("parameters", "START_FAILED", err.value)
        return value

    def block(self, channels, probes):
        lib, cs = self.lib, self.cs
        rc = lib.csoundPerformKsmps(cs)
        self._drain("render", "EARLY_END" if rc > 0 else "RENDER_FAILED", rc)
        self.blocks += 1
        spout = lib.csoundGetSpout(cs)
        master = np.ctypeslib.as_array(spout, shape=(64, channels)).copy()
        taps = {}
        for alias, channel in probes.items():
            samples = np.empty(64, dtype=np.float64)
            lib.csoundGetAudioChannel(cs, channel.encode(), samples.ctypes.data_as(Samples))
            taps[alias] = samples
        if probes:
            self._drain("render", "RENDER_FAILED")
        return master, taps
