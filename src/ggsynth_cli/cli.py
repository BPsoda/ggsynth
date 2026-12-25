"""Command line and stable JSON envelopes."""

import argparse
import io
import os
import re
import signal
import sys
from contextlib import redirect_stdout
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


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            usage(f"Duplicate {option_string}")
        setattr(namespace, self.dest, values)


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
        ("sweep", "Render an ordered grid for one searchable parameter"),
    ]:
        sub = commands.add_parser(name, help=description, description=description)
        sub.add_argument("--json", action="store_true", help="emit one JSON object")
        if name in ("init", "analyze"):
            sub.add_argument("path", type=_absolute, metavar="DIR" if name == "init" else "WAV")
            if name == "analyze":
                sub.add_argument(
                    "--detailed",
                    action="store_true",
                    help="add frequency band energy, peak time and RMS windows (default 20 ms)",
                )
                sub.add_argument(
                    "--window-ms",
                    action=Once,
                    type=_number(1, 60000),
                    metavar="N",
                    help="non-overlapping RMS window in ms (1 to 60000, implies --detailed)",
                )
            continue
        sub.add_argument("patch", type=_absolute, metavar="PATCH")
        sub.add_argument(
            "--timeout-s",
            action=Once,
            type=_number(1, 300),
            metavar="N",
            help="wall time per worker in seconds (default 30)",
        )
        sub.set_defaults(duration_ms=None)
        if name == "inspect":
            continue
        sub.add_argument("--set", action="append", default=[], metavar="K=V")
        sub.add_argument("--duration-ms", action=Once, type=_number(1, 60000), metavar="N")
        sub.add_argument("--strict", action="store_true", help="fail on audio quality warnings")
        if name == "check":
            continue
        sub.add_argument(
            "-o", "--output", action=Once, required=True, type=_absolute, metavar="OUT"
        )
        if name == "sweep":
            sub.add_argument("--vary", action=Once, required=True, metavar="K")
            sub.add_argument(
                "--steps", action=Once, required=True, type=_number(2, 32), metavar="N"
            )
        else:
            sub.add_argument("--probe", action="append", default=[], metavar="NAME")
    return cli


def dispatch(args):
    from . import runner

    if args.command == "init":
        return runner.create(args.path)
    if args.command == "analyze":
        from .artifacts import analyze

        window_ms = (
            args.window_ms if args.window_ms is not None else (20 if args.detailed else None)
        )
        return analyze(args.path, window_ms=window_ms)
    overrides = {}
    for item in getattr(args, "set", ()):
        key, sep, value = item.partition("=")
        if not key or not sep or not value or "=" in value or key in overrides:
            usage(f"Expected a unique --set K=V, got {item!r}")
        overrides[key] = value
    probes = getattr(args, "probe", ())
    if len(set(probes)) != len(probes):
        usage("Duplicate --probe")
    if args.command == "sweep" and args.vary in overrides:
        usage("The varied parameter cannot also be set with --set")
    if args.timeout_s is None:
        args.timeout_s = 30
    return runner.run(args, overrides)


def _detail_summary(details):
    def db(value):
        return f"{value:.2f}" if value is not None else "silent"

    if details["peak_frame"] is None:
        print("  Peak time  none (silent)")
    else:
        print(
            f"  Peak time  {details['peak_time_ms']:.3f} ms  "
            f"frame {details['peak_frame']}  channel {details['peak_channel']}"
        )
    print("  Band (Hz)         Energy   RMS (dBFS)")
    for band in details["bands"]:
        hz = f"{band['low_hz']:g}-{band['high_hz']:g}"
        fraction = band["energy_fraction"]
        share = f"{fraction:.2%}" if fraction is not None else "-"
        print(f"  {hz:<15} {share:>8}   {db(band['rms_dbfs']):>8}")
    windows = details["rms_windows"]
    print(f"  RMS (dBFS) by start time, {details['window_ms']} ms windows")
    for start in range(0, len(windows), 6):
        group = windows[start : start + 6]
        print(
            f"  {group[0]['start_ms']:>9.2f} ms "
            + " ".join(f"{db(w['rms_dbfs']):>8}" for w in group)
        )


def _summary(result):
    if result["ok"]:
        data = result["data"]
        command = result["command"]
        location = data.get("output_dir") or data.get("patch_dir") or data.get("name", "")
        print(f"{command} succeeded  {location}".rstrip())
        if audio := data.get("audio"):
            print(
                f"  {audio['sample_rate']:g} Hz  {audio['channels']} channel(s)  {audio['frames']} frames"
            )
        for key, spec in data.get("parameters", {}).items():
            print(
                f"  {key} = {spec['default']:g} {spec['unit'] or ''}  "
                f"{spec['kind']} [{spec['min']:g}, {spec['max']:g}]  {spec['description']}"
            )
        for key, value in data.get("resolved_params", {}).items():
            print(f"  {key} = {value:g}")
        if probes := data.get("probes"):
            print("  Probes  " + ", ".join(probes))
        if metrics := data.get("metrics"):
            for key, value in metrics.items():
                print(f"  {key} = {encode(value).decode('utf-8')}")
        if "details" in data:
            _detail_summary(data["details"])
        for check in data.get("checks", []):
            print(f"  {check['stage']}  {check['status']}")
        for candidate in data.get("candidates", []):
            stats = candidate["metrics"]
            codes = ", ".join(w["code"] for w in candidate["warnings"])
            print(
                f"  {candidate['path']}  {data['vary']}={candidate['value']}  "
                f"peak={stats['peak']:.6g}  rms={stats['rms']:.6g}  {codes}".rstrip()
            )
        if files := data.get("files"):
            print("  " + ", ".join(files))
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
        # argparse's help and version actions normally write and exit immediately.
        try:
            with redirect_stdout(io.StringIO()) as text:
                args = parser().parse_args(argv)
        except SystemExit as stop:
            if "--json" not in argv:
                sys.stdout.write(text.getvalue())
                return stop.code
            data, warnings = {"text": text.getvalue().strip()}, []
        else:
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
