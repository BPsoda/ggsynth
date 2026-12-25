"""Run one engine instance in a private working copy. Never use stdout as IPC."""

import json
import sys
from pathlib import Path

from . import __version__, analysis, artifacts, csound7, parameters, patch, render
from .protocol import SCHEMA, Failure, atomic_json, response, unexpected


def perform(request, checks):
    if type(request["schema_version"]) is not int or request["schema_version"] != SCHEMA:
        raise Failure(6, "WORKER_PROTOCOL", "worker", "Unsupported request version")
    root = Path.cwd()
    spec = patch.load(root)
    checks.append(dict(stage="manifest", status="ok"))
    duration = request["duration_ms"] or spec.duration_ms
    common = dict(name=spec.name, patch_hash=request["patch_hash"], duration_ms=duration)
    aliases = patch.asset_aliases(root, request["inputs"])
    if aliases:
        common["asset_aliases"] = aliases
    with csound7.open_engine(Path(request["source"])) as cs:
        cs.start((root / "main.orc").read_bytes(), (root / "events.sco").read_bytes())
        checks.append(dict(stage="compile_start", status="ok"))
        audio = dict(cs.audio(), frames=duration * 48)
        checks.append(dict(stage="config", status="ok"))
        common.update(audio=audio, engine=cs.info)
        params = parameters.describe(spec, cs.channels())
        checks.append(dict(stage="channels", status="ok"))
        if request["command"] == "inspect":
            return dict(**common, parameters=params, probes=spec.probes), []

        values = parameters.resolve(params, request["overrides"])
        probes = {}
        for name in request["probes"]:
            if name not in spec.probes:
                raise Failure(
                    3,
                    "PROBE_UNKNOWN",
                    "channels",
                    f"Unknown probe {name!r}",
                    name=name,
                    available=sorted(spec.probes),
                )
            probes[name] = spec.probes[name]
        cs.set_controls(values)
        checks.append(dict(stage="parameters", status="ok"))
        master, taps = render.capture(cs, audio, probes)
        checks.append(dict(stage="render", status="ok"))

    metrics, warnings = analysis.measure(master, audio["sample_rate"])
    if request["strict"] and warnings:
        failure = Failure(5, "STRICT_FAILED", "analysis", "Audio quality warnings in strict mode")
        failure.warnings = warnings
        raise failure
    checks.append(dict(stage="analysis", status="warning" if warnings else "ok"))
    data = dict(**common, resolved_params=values, frames=audio["frames"], metrics=metrics)
    if request["command"] == "check":
        return dict(**data, checks=checks), warnings
    record = dict(
        **data,
        schema_version=SCHEMA,
        cli_version=__version__,
        inputs=request["inputs"],
        warnings=warnings,
    )
    data["files"] = artifacts.write_run(Path(request["output"]), master, taps, record)
    return data, warnings


def main():
    request_file, result_file = map(Path, sys.argv[1:])
    request = json.loads(request_file.read_bytes())
    command = request["command"]
    checks = []
    try:
        data, warnings = perform(request, checks)
        result = response(command, data, warnings)
        status = 0
    except (Exception, KeyboardInterrupt) as exc:
        failure = unexpected(exc)
        if command == "check":
            checks.append(dict(stage=failure.error["stage"], status="failed"))
            failure.error["context"]["checks"] = checks
        result = response(command, failure=failure)
        status = failure.status
    atomic_json(result_file, dict(result, status=status))


if __name__ == "__main__":
    main()
