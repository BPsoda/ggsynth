"""Expose declared channels, validate their hints and resolve CLI overrides."""

import math
import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation, localcontext

from .csound7 import AUDIO, CONTROL, INPUT, OUTPUT, Channel
from .patch import PatchSpec, valid_name
from .protocol import Failure

_KINDS = {1: "integer", 2: "linear", 3: "exponential"}
_MAX_INTEGER = 2**53 - 1
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class ParamSpec:
    kind: str
    default: int | float
    min: int | float
    max: int | float
    unit: str | None = None
    description: str = ""
    searchable: bool = True


def _invalid(name: str, message: str) -> Failure:
    return Failure(3, "CHANNEL_INVALID", "channels", message, name=name)


def _parameter(name: str, channel: Channel, metadata: dict) -> ParamSpec:
    kind = _KINDS.get(channel.behavior)
    values = channel.default, channel.min, channel.max
    if kind is None or not all(map(math.isfinite, values)):
        raise _invalid(name, "Expected integer, linear or exponential hints with finite values")
    if not channel.min < channel.max or not channel.min <= channel.default <= channel.max:
        raise _invalid(name, "Expected min < max and a default in the closed interval")
    if kind == "exponential" and channel.min <= 0:
        raise _invalid(name, "Exponential hints require a positive minimum")
    if kind == "integer":
        if any(abs(x) > _MAX_INTEGER or int(x) != x for x in values):
            raise _invalid(name, "Integer hints must contain exactly representable safe integers")
        values = tuple(map(int, values))
    return ParamSpec(kind, *values, **metadata)


def describe(spec: PatchSpec, channels: dict[str, Channel]) -> dict:
    parameters = {}
    seen = set()
    for name, channel in sorted(channels.items()):
        if not channel.is_type(CONTROL, INPUT):
            continue
        if not valid_name(name) or name.lower() in seen:
            raise _invalid(name, "Invalid or conflicting public channel name")
        seen.add(name.lower())
        parameters[name] = asdict(_parameter(name, channel, spec.parameters.get(name, {})))
    for name in spec.parameters:
        if name not in parameters:
            raise _invalid(name, "Metadata must reference a declared input control channel")
    for name in spec.probes.values():
        if name not in channels or not channels[name].is_type(AUDIO, OUTPUT):
            raise _invalid(name, "Expected a declared output-only audio channel")
    return parameters


def _parse(name: str, text: str, param: dict) -> float | int:
    try:
        if not _NUMBER.fullmatch(text):
            raise ValueError
        number = Decimal(text)
        value = float(number)
        if not math.isfinite(value) or (not value and number):
            raise ValueError
    except (ValueError, InvalidOperation) as exc:
        raise Failure(
            3,
            "PARAM_TYPE",
            "parameters",
            "Expected a finite decimal number",
            name=name,
            actual=text,
        ) from exc
    # Check before rounding to double, e.g. 1.00000000000000001 must not become integer 1.
    integer = param["kind"] == "integer"
    if integer and number != number.to_integral_value():
        raise Failure(3, "PARAM_TYPE", "parameters", "Expected an integer", name=name, actual=text)
    lo, hi = param["min"], param["max"]
    if not Decimal(str(lo)) <= number <= Decimal(str(hi)):
        unit = " " + param["unit"] if param["unit"] else ""
        raise Failure(
            3,
            "PARAM_RANGE",
            "parameters",
            f"{name} must be between {lo} and {hi}{unit}",
            name=name,
            actual=value,
            min=lo,
            max=hi,
        )
    return int(number) if integer else value


def resolve(parameters: dict, overrides: dict[str, str]) -> dict[str, float | int]:
    values = {name: param["default"] for name, param in parameters.items()}
    for name, text in overrides.items():
        if name not in parameters:
            raise Failure(
                3,
                "PARAM_UNKNOWN",
                "parameters",
                f"Unknown parameter {name}",
                name=name,
                available=sorted(parameters),
            )
        values[name] = _parse(name, text, parameters[name])
    return values


def grid(parameters, name, steps):
    if name not in parameters:
        raise Failure(
            3,
            "PARAM_UNKNOWN",
            "parameters",
            f"Unknown parameter {name}",
            name=name,
            available=sorted(parameters),
        )
    param = parameters[name]
    if not param["searchable"]:
        raise Failure(3, "PARAM_NOT_SEARCHABLE", "parameters", f"Cannot sweep {name}", name=name)
    lo, hi, kind = param["min"], param["max"], param["kind"]
    n = steps - 1
    values = [lo]
    for i in range(1, n):
        t = i / n
        if kind == "integer":
            # Exact rational arithmetic, including negative halfway cases.
            point = lo + (2 * (hi - lo) * i + n) // (2 * n)
        elif kind == "exponential":
            # Round to double only after log interpolation. The binary64-only
            # expression gives 879.9999999999998 for the replayable 880 Hz take.
            with localcontext(prec=50):
                left, right = Decimal(lo).ln(), Decimal(hi).ln()
                point = float((left + (right - left) * i / n).exp())
        elif math.isfinite(hi - lo):
            point = lo + (hi - lo) * t
        else:
            point = lo * (1 - t) + hi * t
        values.append(point)
    values.append(hi)
    if any(x >= y for x, y in zip(values, values[1:])):
        raise Failure(
            3,
            "GRID_INVALID",
            "parameters",
            "Grid must contain distinct increasing values",
            name=name,
            steps=steps,
            min=lo,
            max=hi,
        )
    return dict(kind=kind, min=lo, max=hi, values=values)
