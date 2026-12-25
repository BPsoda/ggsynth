from dataclasses import replace
import math

import pytest

from ggsynth_cli.csound7 import Channel
from ggsynth_cli.parameters import describe, resolve
from ggsynth_cli.patch import PatchSpec
from ggsynth_cli.protocol import Failure

PATCH = PatchSpec("ping", 350, {}, {})
INTEGER = Channel(17, 1, 0, -1, 2)
FREQ = Channel(17, 3, 440, 110, 1760)
PROBE = Channel(34, 0, 0, 0, 0)


def test_project_global_controls_only():
    spec = replace(
        PATCH, parameters={"f": {"unit": "Hz", "searchable": False}}, probes={"dry": "probe.dry"}
    )
    channels = {
        "probe.dry": PROBE,
        "probe.extra": PROBE,
        "f": FREQ,
        "internal": replace(FREQ, flags=49),
        "other": replace(PROBE, flags=18),
        "count": replace(INTEGER, flags=17 | 128),
    }
    assert describe(spec, channels) == {
        "count": dict(
            kind="integer", min=-1, max=2, default=0, description="", searchable=True, unit=None
        ),
        "f": dict(
            kind="exponential",
            min=110,
            max=1760,
            default=440,
            description="",
            searchable=False,
            unit="Hz",
        ),
    }
    assert describe(PATCH, {"probe.internal": PROBE}) == {}


@pytest.mark.parametrize(
    "bad",
    [
        {"behavior": 0},
        {"behavior": 4},
        {"behavior": 3},
        {"min": 0, "max": 0},
        {"min": 1, "max": -1},
        {"default": 3},
        {"min": math.nan},
        {"max": math.inf},
        {"default": -math.inf},
        {"default": 0.5},
        {"max": 1.5},
        {"min": -(2**53)},
        {"max": 2**53},
    ],
)
def test_invalid_hints(bad):
    with pytest.raises(Failure) as exc:
        describe(PATCH, {"x": replace(INTEGER, **bad)})
    assert exc.value.error["code"] == "CHANNEL_INVALID"


@pytest.mark.parametrize(
    ("spec", "channels"),
    [
        (PATCH, {"x": FREQ, "X": FREQ}),
        (PATCH, {"x/y": FREQ}),
        (PATCH, {"LPT9": FREQ}),
        (replace(PATCH, parameters={"f": {}}), {}),
        (replace(PATCH, probes={"dry": "probe.dry"}), {}),
        (replace(PATCH, probes={"dry": "probe.dry"}), {"probe.dry": replace(PROBE, flags=50)}),
    ],
)
def test_bad_names_and_missing_or_bidirectional_channels(spec, channels):
    with pytest.raises(Failure) as exc:
        describe(spec, channels)
    assert exc.value.error["code"] == "CHANNEL_INVALID"


@pytest.mark.parametrize(
    "value",
    [
        "0.5",
        "NaN",
        "-Inf",
        "1_0",
        "",
        "1.000000000000000000001",
        "1 Hz",
        "1e9999",
        "1e-9999",
        "０",
        " 1",
        "0x1",
    ],
)
def test_invalid_numbers(value):
    with pytest.raises(Failure) as exc:
        resolve(describe(PATCH, {"x": INTEGER}), {"x": value})
    assert exc.value.status == 3
    assert exc.value.error["code"] == "PARAM_TYPE"


def test_resolution():
    params = describe(PATCH, {"f": FREQ, "x": INTEGER})
    assert resolve(params, {"f": "+6.60e2"}) == {"f": 660, "x": 0}
    assert resolve(params, {"x": "-10e-1"}) == {"f": 440, "x": -1}
    assert resolve(params, {"f": "1760", "x": "2.0"}) == {"f": 1760, "x": 2}
    with pytest.raises(Failure) as exc:
        resolve(params, {"f": "2000"})
    assert exc.value.error["code"] == "PARAM_RANGE"
    with pytest.raises(Failure) as exc:
        resolve(params, {"F": "220"})
    assert exc.value.error["code"] == "PARAM_UNKNOWN"
    assert exc.value.error["context"]["available"] == ["f", "x"]
