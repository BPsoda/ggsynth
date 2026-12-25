"""Run one engine instance in a private working copy. Never use stdout as IPC."""

import json
import sys
from pathlib import Path

from . import __version__, analysis, artifacts, csound7, parameters, patch, render
from .protocol import SCHEMA, Failure, atomic_json, response, unexpected


def perform(request):
    if request["schema_version"] != SCHEMA:
        raise Failure(6, "WORKER_PROTOCOL", "worker", "Unsupported request version")
    root = Path.cwd()
    spec = patch.load(root)
    duration = request["duration_ms"] or spec.duration_ms
    common = dict(name=spec.name, patch_hash=request["patch_hash"], duration_ms=duration)
    with csound7.open_engine() as cs:
        cs.start((root / "main.orc").read_bytes(), (root / "events.sco").read_bytes())
        audio = dict(cs.audio(), frames=duration * 48)
        common.update(audio=audio, engine=cs.info)
        params = parameters.describe(spec, cs.channels())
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
        master, taps = render.capture(cs, audio, probes)

    metrics, warnings = analysis.measure(master, audio["sample_rate"])
    data = dict(**common, resolved_params=values, frames=audio["frames"], metrics=metrics)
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
    try:
        data, warnings = perform(request)
        result = response(command, data, warnings)
        status = 0
    except (Exception, KeyboardInterrupt) as exc:
        failure = unexpected(exc)
        result = response(command, failure=failure)
        status = failure.status
    atomic_json(result_file, dict(result, status=status))


if __name__ == "__main__":
    main()
