"""Shared diagnostics for the parent and worker."""

import json
from pathlib import Path

SCHEMA = 1


def encode(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def atomic_json(path: Path, value):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(encode(value) + b"\n")
    temp.replace(path)


def response(command, data=None, warnings=None, failure=None):
    return dict(
        schema_version=SCHEMA,
        command=command,
        ok=failure is None,
        data=data,
        warnings=failure.warnings if failure else warnings or [],
        errors=[failure.error] if failure else [],
    )


def unexpected(exc):
    if isinstance(exc, Failure):
        return exc
    if isinstance(exc, OSError):
        return Failure(6, "IO_ERROR", "io", str(exc))
    if isinstance(exc, KeyboardInterrupt):
        return Failure(6, "INTERRUPTED", "worker", "Interrupted")
    return Failure(70, "INTERNAL", "host", f"{type(exc).__name__}: {exc}")


def diagnostic(code, stage, message, **context):
    return dict(code=code, stage=stage, message=message, context=context)


class Failure(Exception):
    def __init__(self, status, code, stage, message, **context):
        super().__init__(message)
        self.status = status
        self.error = diagnostic(code, stage, message, **context)
        self.warnings = []
