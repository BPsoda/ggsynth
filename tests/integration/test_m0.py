"""Real library gate. A missing or incompatible library must fail this test."""

from pathlib import Path

import numpy as np
import pytest

from ggsynth_cli import csound7

TEMPLATE = Path(csound7.__file__).parent / "templates"


@pytest.mark.parametrize("attempt", range(2))
def test_real_template(attempt):
    with csound7.open_engine() as cs:
        assert cs.info == {"version": 7000, "sample_bytes": 8}
        cs.start((TEMPLATE / "main.orc").read_bytes(), (TEMPLATE / "events.sco").read_bytes())
        assert cs.audio() == dict(sample_rate=48000, ksmps=64, channels=1, zero_dbfs=1)
        channels = cs.channels()
        assert channels["freq"] == csound7.Channel(17, 3, 440, 110, 1760)
        assert channels["level"] == csound7.Channel(17, 2, 0.5, 0, 1)
        assert channels["probe.dry"].flags == 34
        assert cs.control("freq") == cs.control("level") == 0
        cs.set_controls({"freq": 2000})
        assert cs.control("freq") == 2000
        cs.set_controls({key: channels[key].default for key in ("level", "freq")})
        blocks = [cs.block(1, {"dry": "probe.dry"}) for _ in range(263)]
        master = np.concatenate([m[:, 0] for m, _ in blocks])
        dry = np.concatenate([p["dry"] for _, p in blocks])
        assert len(master) == len(dry) == cs.blocks * 64 == 16832
        assert master[:16800].shape == (16800,)
        assert np.max(np.abs(master[:16800])) == pytest.approx(0.5, abs=0.001)
        np.testing.assert_array_equal(master[:16800], dry[:16800])
