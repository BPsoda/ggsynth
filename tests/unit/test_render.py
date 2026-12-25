"""Simulate block boundaries and exceptional values without an audio device."""

import numpy as np
import pytest

from ggsynth_cli.protocol import Failure
from ggsynth_cli.render import capture


class Source:
    def __init__(self):
        self.calls = 0
        self.invalid = None

    def block(self, channels, probes):
        x = np.arange(64, dtype=np.float64) + self.calls * 64
        self.calls += 1
        master = np.stack((x, -x), axis=1)
        taps = {key: x.copy() for key in probes}
        if self.invalid and self.calls == 2:
            signal, value = self.invalid
            if signal == "master":
                master[7, 1] = value
            else:
                taps["dry"][7] = value
        return master, taps


@pytest.mark.parametrize("frames", [48, 192, 16800])
def test_block_copy_and_crop(frames):
    cs = Source()
    audio = dict(frames=frames, ksmps=64, channels=2)
    master, taps = capture(cs, audio, {"dry": "probe.dry", "send": "probe.send"})
    assert cs.calls == (frames + 63) // 64
    assert master.dtype == np.float32
    x = np.arange(frames, dtype=np.float32)
    np.testing.assert_array_equal(master, np.stack((x, -x), axis=1))
    for key in ("dry", "send"):
        assert taps[key].dtype == np.float32
        np.testing.assert_array_equal(taps[key], x)


@pytest.mark.parametrize("signal,channel", [("master", 1), ("probe.dry", 0)])
@pytest.mark.parametrize("invalid", [np.nan, -np.inf, np.inf, 1e40])
def test_a09_nonfinite_before_and_after_conversion(signal, channel, invalid):
    cs = Source()
    cs.invalid = (signal, invalid)
    with pytest.raises(Failure) as caught:
        capture(cs, dict(frames=144, ksmps=64, channels=2), {"dry": "probe.dry"})
    failure = caught.value
    assert failure.status == 5
    assert failure.error["code"] == "NONFINITE"
    assert failure.error["context"] == dict(signal=signal, frame=71, channel=channel)
    assert cs.calls == 2
