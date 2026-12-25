"""Patch v1 validation and copying. Only a private snapshot reaches the worker."""

import hashlib
import os
import posixpath
import re
import stat
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from .protocol import Failure

ENTRIES = ("events.sco", "main.orc", "patch.toml")
MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 1024
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}")
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)


@dataclass(frozen=True)
class PatchSpec:
    name: str
    duration_ms: int
    parameters: dict
    probes: dict[str, str]


def _device(name: str) -> bool:
    return bool(_DEVICE.fullmatch(name.partition(".")[0].partition(":")[0].rstrip()))


def valid_name(name: str) -> bool:
    return isinstance(name, str) and bool(_NAME.fullmatch(name)) and not _device(name)


def validate_name(name: str) -> None:
    if not valid_name(name):
        raise Failure(
            2,
            "PATH_INVALID",
            "init",
            "Choose a non-device directory name starting with an English letter, "
            "using only English letters, digits or underscores (1 to 48 characters)",
            name=name,
        )


def init(dest: Path, name: str) -> None:
    validate_name(name)
    for entry in ENTRIES:
        text = (Path(__file__).parent / "templates" / entry).read_text(encoding="utf-8")
        if entry == "patch.toml":
            text = text.replace('name = "ping"', f'name = "{name}"', 1)
        with (dest / entry).open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)


def _component(path: Path):
    if _device(path.name) or ":" in path.name:
        raise Failure(2, "PATH_INVALID", "paths", "Reserved Windows path", path=str(path))
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise Failure(2, "PATH_INVALID", "paths", "Links are not allowed", path=str(path))
    return info


def validate_path(path: Path) -> None:
    # Do not call resolve() before checking the original path components.
    path = path.absolute()
    for component in (*reversed(path.parents), path):
        _component(component)


def _invalid(message: str, **context) -> Failure:
    return Failure(3, "MANIFEST_INVALID", "manifest", message, **context)


def _table(data: dict, key: str) -> dict:
    table = data.get(key, {})
    if not isinstance(table, dict):
        raise _invalid(f"{key} must be a table")
    seen = set()
    for name in table:
        if not valid_name(name) or name.lower() in seen:
            raise _invalid(f"Invalid or conflicting {key} name", name=name)
        seen.add(name.lower())
    return dict(sorted(table.items()))


def load(root: Path) -> PatchSpec:
    for name in ENTRIES:
        if not (root / name).is_file():
            raise _invalid(f"Missing required file {name}", path=name)
    try:
        with (root / "patch.toml").open("rb") as file:
            data = tomllib.load(file)
    except (ValueError, RecursionError) as exc:
        # TOMLDecodeError and UTF-8 errors are ValueErrors. Overlong integers
        # can also raise a plain ValueError directly from int() in tomllib.
        raise _invalid(str(exc), path="patch.toml") from exc
    unknown = data.keys() - {"schema_version", "name", "duration_ms", "parameters", "probes"}
    if unknown:
        raise _invalid("Unknown manifest keys", keys=sorted(unknown))
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise _invalid("schema_version must be the integer 1")
    if not valid_name(data.get("name")):
        raise _invalid("Missing or invalid Patch name")
    duration = data.get("duration_ms")
    if type(duration) is not int or not 1 <= duration <= 60000:
        raise _invalid("duration_ms must be an integer between 1 and 60000")
    parameters = _table(data, "parameters")
    allowed = {"unit": str, "description": str, "searchable": bool}
    for name, meta in parameters.items():
        if not isinstance(meta, dict):
            raise _invalid("Expected a parameter metadata table", name=name)
        for key, value in meta.items():
            if type(value) is not allowed.get(key):
                raise _invalid("Unknown or mistyped parameter metadata", name=name, key=key)
    probes = _table(data, "probes")
    if len(probes) > 8:
        raise _invalid("At most eight probes are supported")
    for alias, channel in probes.items():
        if channel != f"probe.{alias}":
            raise _invalid(f"Probe {alias} must map to probe.{alias}", name=alias)
    return PatchSpec(data["name"], duration, parameters, probes)


# Preflight obvious literal paths only. Macros, dynamic names and arbitrary native
# operations still require a trusted author. The engine owns the source language.
_LITERAL = re.compile(
    r'(?:^\s*#\s*include|\b(?:diskin2?|soundin|filelen|filevalid|fout)(?:\s*\()?)\s*"([^"]+)"'
)


def _validate_text(path: Path, relative: str) -> None:
    try:
        with path.open(encoding="utf-8") as file:
            for line_no, line in enumerate(file, 1):
                if "\x00" in line:
                    raise _invalid("Embedded NUL in source", path=relative, line=line_no)
                if path.suffix == ".sco" or line.lstrip().startswith(("//", "/*")):
                    continue
                for match in _LITERAL.finditer(line.partition(";")[0]):
                    name = match[1]
                    normalized = posixpath.normpath(name.replace("\\", "/"))
                    if (
                        PureWindowsPath(name).anchor
                        or any(_device(part) for part in normalized.split("/"))
                        or normalized == ".."
                        or normalized.startswith("../")
                    ):
                        raise Failure(
                            2,
                            "PATH_INVALID",
                            "paths",
                            "Use a Patch-relative path",
                            path=name,
                            source=relative,
                            line=line_no,
                        )
    except UnicodeDecodeError as exc:
        raise _invalid("Expected UTF-8 text", path=relative) from exc


def snapshot(source: Path, dest: Path) -> list[dict]:
    validate_path(source)
    if not source.is_dir() or dest.resolve().is_relative_to(source.resolve()):
        raise Failure(2, "PATH_INVALID", "paths", "Invalid Patch directory", path=str(source))
    records = []
    remaining = MAX_BYTES
    pending = [source]
    while pending:
        directory = pending.pop()
        (dest / directory.relative_to(source)).mkdir()
        for path in directory.iterdir():
            info = _component(path)
            if info is None:
                raise Failure(6, "IO_ERROR", "snapshot", "Patch changed", path=str(path))
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
                continue
            if not stat.S_ISREG(info.st_mode):
                raise Failure(2, "PATH_INVALID", "paths", "Expected a regular file", path=str(path))
            if len(records) >= MAX_FILES or info.st_size > remaining:
                raise Failure(
                    6,
                    "RESOURCE_LIMIT",
                    "snapshot",
                    "Patch exceeds file count or size limit",
                    max_files=MAX_FILES,
                    max_bytes=MAX_BYTES,
                )
            relative = path.relative_to(source).as_posix()
            target = dest / relative
            digest = hashlib.sha256()
            with path.open("rb") as src, target.open("xb") as out:
                while chunk := src.read(1024 * 1024):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise Failure(6, "RESOURCE_LIMIT", "snapshot", "Patch exceeds size limit")
                    digest.update(chunk)
                    out.write(chunk)
                size = out.tell()
            if path.suffix in {".orc", ".sco", ".udo", ".inc"}:
                _validate_text(target, relative)
            records.append(dict(path=relative, size=size, sha256=digest.hexdigest()))
    return sorted(records, key=lambda item: item["path"])


def asset_aliases(work: Path, inputs: list[dict]) -> dict[str, str]:
    """Bridge Csound 7000's narrow Windows open() in this disposable copy only."""
    if sys.platform != "win32":
        return {}
    aliases = {}
    for item in inputs:
        name = item["path"]
        if not name.startswith("assets/") or name.isascii():
            continue
        # Keep boundaries intact even on multibyte system code pages.
        parts = [part.encode("utf-8").decode("mbcs", "replace") for part in name.split("/")]
        alias = "/".join(parts)
        if alias == name:
            continue
        if any(
            part in {"", ".", ".."} or "/" in part or "\\" in part or ":" in part or _device(part)
            for part in parts
        ):
            raise Failure(2, "PATH_INVALID", "paths", "Unsafe Windows asset alias", path=name)
        target = work / alias
        if target.exists() or any((work / p).is_file() for p in Path(alias).parents):
            raise Failure(
                2, "PATH_INVALID", "paths", "Windows asset alias collision", path=name, alias=alias
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(work / name, target)
        aliases[name] = alias
    return aliases
