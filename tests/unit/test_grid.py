import math

import pytest

from ggsynth_cli.parameters import grid
from ggsynth_cli.protocol import Failure


@pytest.mark.parametrize(
    "kind,lo,hi,n,expected",
    [
        ("integer", -5, -2, 3, [-5, -3, -2]),
        ("integer", -2, 3, 3, [-2, 1, 3]),
        ("integer", 0, 31, 32, list(range(32))),
        ("integer", -(2**53 - 1), 2**53 - 1, 3, [-(2**53 - 1), 0, 2**53 - 1]),
        ("exponential", 110, 1760, 5, [110, 220, 440, 880, 1760]),
        ("linear", -1e308, 1e308, 3, [-1e308, 0.0, 1e308]),
        ("linear", -0.5, 0.5, 5, [-0.5, -0.25, 0, 0.25, 0.5]),
    ],
)
def test_grid(kind, lo, hi, n, expected):
    spec = dict(kind=kind, min=lo, max=hi, searchable=True)
    points = grid({"value": spec}, "value", n)["values"]
    assert points[0] == lo and points[-1] == hi
    assert points == pytest.approx(expected)


@pytest.mark.parametrize(
    "kind,hi",
    [
        ("integer", 2),
        ("linear", math.nextafter(1.0, 2.0)),
        ("exponential", math.nextafter(1.0, 2.0)),
    ],
)
def test_too_few_distinct_points(kind, hi):
    spec = dict(kind=kind, min=1, max=hi, searchable=True)
    with pytest.raises(Failure) as raised:
        grid({"value": spec}, "value", 3)
    assert raised.value.error["code"] == "GRID_INVALID"
