"""Parent-side snapshot, worker protocol and atomic publication."""

import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import __version__, patch, process
from .protocol import SCHEMA, Failure, atomic_json, encode, unexpected


def _exists(path):
    if os.path.lexists(path):
        raise Failure(2, "OUTPUT_EXISTS", "paths", f"Output already exists: {path}", path=str(path))


def _publish(source, target):
    try:
        if os.name == "nt":
            source.rename(target)  # Windows refuses to replace a directory.
        else:
            # POSIX rename can silently replace an empty directory after preflight.
            from cffi import FFI

            ffi = FFI()
            ffi.cdef("int renameat2(int, const char *, int, const char *, unsigned int);")
            libc = ffi.dlopen(None)
            if libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 1):
                raise OSError(ffi.errno, os.strerror(ffi.errno), str(target))
    except OSError:
        _exists(target)
        raise


@contextmanager
def staging(target, source=None):
    patch.validate_path(target)
    if source is not None and target.resolve().is_relative_to(source.resolve()):
        raise Failure(2, "PATH_INVALID", "paths", "Output must be outside the patch")
    _exists(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".ggsynth-") as tmp:
        stage = Path(tmp) / "output"
        stage.mkdir()
        yield stage
        _publish(stage, target)


def create(target):
    with staging(target) as out:
        patch.init(out, target.name)
        files = sorted(p.name for p in out.iterdir())
    return dict(patch_dir=str(target), files=files), []


def _regular(path):
    return path.is_file() and not path.is_symlink() and not path.is_junction()


def _invalid(message, **context):
    raise Failure(6, "WORKER_PROTOCOL", "worker", message, **context)


def _check_files(out, data, request):
    import soundfile as sf

    expected = {"run.json", "master.wav", *(f"probe.{name}.wav" for name in request["probes"])}
    if (
        not out.is_dir()
        or out.is_symlink()
        or out.is_junction()
        or sorted(data["files"]) != sorted(expected)
        or {p.name for p in out.iterdir()} != expected
        or not all(_regular(out / name) for name in expected)
    ):
        _invalid("Unexpected output files")
    record = json.loads((out / "run.json").read_bytes())
    if (
        type(record["schema_version"]) is not int
        or record["schema_version"] != SCHEMA
        or record["inputs"] != request["inputs"]
        or any(record[k] != v for k, v in data.items() if k != "files")
    ):
        _invalid("Run record disagrees with worker response")
    outputs = record["outputs"]
    if sorted(item["path"] for item in outputs) != sorted(expected - {"run.json"}):
        _invalid("Run record has unexpected output names")
    for item in outputs:
        path = out / item["path"]
        channels = data["audio"]["channels"] if path.name == "master.wav" else 1
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        info = sf.info(path)
        if (
            info.format != "WAV"
            or info.subtype != "FLOAT"
            or info.frames != data["frames"]
            or info.samplerate != 48000
            or info.channels != channels
            or item["size"] != path.stat().st_size
            or item["sha256"] != digest
        ):
            _invalid("WAV header or digest mismatch", file=path.name)


def _result(path, request, logs):
    if not _regular(path):
        _invalid("Worker did not return a regular result file", **logs)
    try:
        result = json.loads(path.read_bytes())
        encode(result)  # reject NaN/Infinity
        status = result["status"]
        if (
            type(result["schema_version"]) is not int
            or type(status) is not int
            or result["schema_version"] != SCHEMA
            or result["command"] != request["command"]
            or result["ok"] is not (status == 0)
            or status not in (0, 2, 3, 4, 5, 6, 70)
            or not isinstance(result["warnings"], list)
            or not isinstance(result["errors"], list)
            or (result["data"] is None) != (status != 0)
        ):
            _invalid("Inconsistent worker response")
        for diag in result["warnings"] + result["errors"]:
            if not isinstance(diag["context"], dict) or not all(
                isinstance(diag[k], str) for k in ("code", "stage", "message")
            ):
                _invalid("Malformed diagnostic")
        if status:
            (error,) = result["errors"]
            failure = Failure(
                status, error["code"], error["stage"], error["message"], **error["context"]
            )
            failure.warnings = result["warnings"]
            raise failure
        data = result["data"]
        frames = request["duration_ms"] * 48
        if (
            result["errors"]
            or type(data["audio"]["frames"]) is not int
            or data["patch_hash"] != request["patch_hash"]
            or data["audio"]["frames"] != frames
            or data["duration_ms"] != request["duration_ms"]
            or data["audio"]["channels"] not in (1, 2)
            or data["audio"]["sample_rate"] != 48000
        ):
            _invalid("Unexpected audio configuration or patch hash")
        if request["command"] != "inspect":
            if type(data["frames"]) is not int or data["frames"] != frames:
                _invalid("Unexpected frame count")
            if request["command"] == "render":
                _check_files(Path(request["output"]), data, request)
        return data, result["warnings"]
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        _invalid(f"Invalid worker response: {exc}", **logs)


@dataclass
class Plan:
    root: Path
    source: Path
    inputs: list
    duration_ms: int
    timeout: int

    def run(self, command, overrides=None, probes=(), output=None, strict=False):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            task = Path(tmp)
            work = shutil.copytree(self.root / "snapshot", task / "work")
            request = dict(
                schema_version=SCHEMA,
                command=command,
                source=str(self.source),
                strict=strict,
                inputs=self.inputs,
                patch_hash=hashlib.sha256(encode(self.inputs)).hexdigest(),
                duration_ms=self.duration_ms,
                overrides=overrides or {},
                probes=sorted(probes),
                output=str(output) if output else None,
            )
            req, result = task / "request.json", task / "result.json"
            atomic_json(req, request)
            logs = process.execute(req, result, work, self.timeout)
            return _result(result, request, logs)


@contextmanager
def plan(source, duration_ms, timeout):
    patch.validate_path(source)
    with tempfile.TemporaryDirectory(prefix="ggsynth-") as tmp:
        root = Path(tmp)
        snapshot = root / "snapshot"
        if root.resolve().is_relative_to(source.resolve()):
            raise Failure(2, "PATH_INVALID", "paths", "Patch must not contain the temporary root")
        inputs = patch.snapshot(source, snapshot)
        spec = patch.load(snapshot)
        yield Plan(root, source, inputs, duration_ms or spec.duration_ms, timeout)


def run(args, overrides):
    try:
        return _dispatch(args, overrides)
    except Failure as exc:
        if args.command == "check":
            exc.error["context"].setdefault(
                "checks", [dict(stage=exc.error["stage"], status="failed")]
            )
        raise


def _dispatch(args, overrides):
    source = args.patch
    with plan(source, args.duration_ms, args.timeout_s) as task:
        if args.command == "inspect":
            return task.run("inspect")
        if args.command == "check":
            return task.run("check", overrides, strict=args.strict)
        with staging(args.output, source) as out:
            if args.command == "sweep":
                data, warnings = _sweep(task, out, args, overrides)
            else:
                data, warnings = task.run("render", overrides, args.probe, out, args.strict)
        return dict(**data, output_dir=str(args.output)), warnings


def _sweep(task, out, args, overrides):
    from .parameters import grid, resolve

    info, _ = task.run("inspect")
    common = resolve(info["parameters"], overrides)
    points = grid(info["parameters"], args.vary, args.steps)
    candidates = []
    for index, value in enumerate(points["values"]):
        directory = f"{index:03}"
        try:
            target = out / directory
            target.mkdir()
            candidate, warnings = task.run(
                "render", {**overrides, args.vary: str(value)}, output=target, strict=args.strict
            )
            if candidate["resolved_params"] != {**common, args.vary: value}:
                _invalid("Candidate parameters differ from discovery")
            candidates.append(
                dict(
                    index=index,
                    value=value,
                    path=directory,
                    metrics=candidate["metrics"],
                    warnings=warnings,
                )
            )
        except (Exception, KeyboardInterrupt) as exc:
            failure = unexpected(exc)
            failure.error["context"].update(index=index, value=value)
            raise failure
    data = dict(
        vary=args.vary,
        steps=args.steps,
        grid=points,
        candidates=candidates,
        overrides={k: common[k] for k in overrides},
        duration_ms=task.duration_ms,
        engine=info["engine"],
        patch_hash=info["patch_hash"],
    )
    atomic_json(out / "sweep.json", dict(data, schema_version=SCHEMA, cli_version=__version__))
    return data, []
