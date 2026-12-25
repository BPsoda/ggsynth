"""Command line and stable JSON envelopes."""

import argparse
import os
import re
import signal
import sys
from pathlib import Path

from . import __version__
from .protocol import Failure, encode, response, unexpected


def usage(message):
    raise Failure(2, "USAGE", "cli", message)


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        usage(message)


def _number(low, high):
    def parse(value):
        if not re.fullmatch("[0-9]+", value) or not low <= int(value) <= high:
            raise argparse.ArgumentTypeError(f"expected an integer from {low} to {high}")
        return int(value)

    return parse


def _absolute(value):
    if not value:
        usage("Path cannot be empty")
    if ".." in Path(value).parts:
        from .patch import validate_path

        validate_path(Path(value).absolute())
    return Path(os.path.abspath(value))


def parser():
    cli = Parser(prog="ggsynth", description="Offline rendering of trusted native Csound patches.")
    cli.add_argument("--version", action="version", version=f"ggsynth {__version__}")
    commands = cli.add_subparsers(dest="command", required=True)
    for name, description in [
        ("init", "Create a new patch"),
        ("inspect", "List public controls and probes without performing audio"),
        ("check", "Trial-render in memory and report ordered checks"),
        ("render", "Write a 48 kHz FLOAT WAV and run record"),
        ("analyze", "Measure a mono or stereo WAV"),
    ]:
        sub = commands.add_parser(name, help=description, description=description)
        sub.add_argument("--json", action="store_true", help="emit one JSON object")
        if name in ("init", "analyze"):
            sub.add_argument("path", type=_absolute, metavar="DIR" if name == "init" else "WAV")
            continue
        sub.add_argument("patch", type=_absolute, metavar="PATCH")
        sub.add_argument("--timeout-s", type=_number(1, 300), default=30, metavar="N")
        sub.set_defaults(duration_ms=None)
        if name == "inspect":
            continue
        sub.add_argument("--set", action="append", default=[], metavar="K=V")
        sub.add_argument("--duration-ms", type=_number(1, 60000), metavar="N")
        sub.add_argument("--strict", action="store_true", help="fail on audio quality warnings")
        if name == "check":
            continue
        sub.add_argument("-o", "--output", required=True, type=_absolute, metavar="OUT")
        sub.add_argument("--probe", action="append", default=[], metavar="NAME")
    return cli


def dispatch(args):
    from . import runner

    if args.command == "init":
        return runner.create(args.path)
    if args.command == "analyze":
        from .artifacts import analyze

        return analyze(args.path)
    overrides = {}
    for item in getattr(args, "set", ()):
        key, sep, value = item.partition("=")
        if not key or not sep or not value or "=" in value or key in overrides:
            usage(f"Expected a unique --set K=V, got {item!r}")
        overrides[key] = value
    probes = getattr(args, "probe", ())
    if len(set(probes)) != len(probes):
        usage("Duplicate --probe")
    return runner.run(args, overrides)


def _summary(result):
    if result["ok"]:
        print(f"{result['command']} succeeded")
        for key, value in result["data"].items():
            print(f"  {key} = {encode(value).decode('utf-8')}")
    for entry in result["warnings"] + result["errors"]:
        print(f"[{entry['stage']}] {entry['code']}  {entry['message']}", file=sys.stderr)
        if entry["context"]:
            print(encode(entry["context"]).decode("utf-8"), file=sys.stderr)


def main(argv=None):
    if argv is None and os.name == "posix":
        signal.signal(signal.SIGTERM, signal.default_int_handler)
    argv = sys.argv[1:] if argv is None else argv
    command = argv[0] if argv and not argv[0].startswith("-") else None
    try:
        args = parser().parse_args(argv)
        command = args.command
        data, warnings = dispatch(args)
        result = response(command, data, warnings)
        status = 0
    except (Exception, KeyboardInterrupt) as exc:
        failure = unexpected(exc)
        result = response(command, failure=failure)
        status = failure.status
    if "--json" in argv:
        sys.stdout.buffer.write(encode(result) + b"\n")
    else:
        _summary(result)
    return status
