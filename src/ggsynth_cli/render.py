"""Copy native engine blocks into the exact float32 export window."""

import numpy as np

from .protocol import Failure


def _copy(samples, target, start, name):
    output = target[start : start + len(samples)]
    source = samples[: len(output)]
    if not np.isfinite(source).all():
        _nonfinite(source, start, name)
    output[:] = source
    if not np.isfinite(output).all():
        _nonfinite(output, start, name)


def _nonfinite(samples, start, name):
    indices = np.argwhere(~np.isfinite(samples))[0]
    raise Failure(
        5,
        "NONFINITE",
        "render",
        f"Non-finite {samples.dtype} sample in {name}",
        signal=name,
        frame=start + int(indices[0]),
        channel=int(indices[1]) if samples.ndim == 2 else 0,
    )


def capture(cs, audio: dict, probes: dict) -> tuple[np.ndarray, dict]:
    frames, channels = audio["frames"], audio["channels"]
    master = np.empty((frames, channels), dtype=np.float32)
    taps = {alias: np.empty(frames, dtype=np.float32) for alias in probes}
    # Explicitly detect conversion overflow and report its position.
    with np.errstate(over="ignore", invalid="ignore"):
        for start in range(0, frames, audio["ksmps"]):
            block, probe_blocks = cs.block(channels, probes)
            _copy(block, master, start, "master")
            for alias, tap in taps.items():
                _copy(probe_blocks[alias], tap, start, probes[alias])
    return master, taps
