"""Offline measurements on the exact float32 sequence used for export."""

import math

import numpy as np

from .protocol import Failure, diagnostic

WINDOW = 2048
HOP = 512
BATCH = 128


def _db(value):
    return 20 * math.log10(value) if value else None


def _centroid(samples, sample_rate):
    window = np.hanning(WINDOW)
    magnitude = np.zeros(WINDOW // 2 + 1)
    # Include the right overlap of each batch, padding past the end of the recording.
    for start in range(0, len(samples), HOP * BATCH):
        count = min(BATCH, math.ceil((len(samples) - start) / HOP))
        span = (count - 1) * HOP + WINDOW
        segment = samples[start : start + span]
        if len(segment) < span:
            segment = np.pad(segment, ((0, span - len(segment)), (0, 0)))
        views = np.lib.stride_tricks.sliding_window_view(segment, WINDOW, axis=0)[::HOP]
        spectrum = np.fft.rfft(views * window, axis=-1)
        magnitude += np.abs(spectrum).sum(axis=(0, 1))
    total = magnitude.sum()
    frequencies = np.fft.rfftfreq(WINDOW, 1 / sample_rate)
    return float(frequencies @ magnitude / total) if total else None


def measure(master: np.ndarray, sample_rate: int) -> tuple[dict, list[dict]]:
    """Compute channel-preserving statistics and quality warnings for the master."""
    if not len(master):
        raise Failure(3, "AUDIO_FORMAT", "analysis", "Audio contains no frames")
    if master.ndim == 1:
        master = master[:, None]
    if not np.isfinite(master).all():
        frame, channel = np.unravel_index(np.argmax(~np.isfinite(master)), master.shape)
        raise Failure(
            5,
            "NONFINITE",
            "analysis",
            "Non-finite audio sample",
            frame=int(frame),
            channel=int(channel),
        )

    # Limit temp arrays for the largest supported input (60 s at 192 kHz stereo).
    sums = np.zeros(master.shape[1])
    peak, energy, over = 0.0, 0.0, 0
    for start in range(0, len(master), HOP * BATCH):
        block = master[start : start + HOP * BATCH].astype(np.float64)
        sums += block.sum(axis=0)
        energy += np.square(block).sum()
        absolute = np.abs(block)
        peak = max(peak, float(absolute.max()))
        over += np.count_nonzero(absolute > 1)

    rms = math.sqrt(energy / master.size)
    tail = master[-round(sample_rate * 0.02) :].astype(np.float64)
    tail_rms = math.sqrt(np.square(tail).mean())
    metrics = dict(
        peak=peak,
        peak_dbfs=_db(peak),
        rms=rms,
        rms_dbfs=_db(rms),
        dc_offset=(sums / len(master)).tolist(),
        over_full_scale_samples=over,
        tail_rms_dbfs=_db(tail_rms),
        spectral_centroid_hz=_centroid(master, sample_rate),
    )

    warnings = []
    if peak < 0.0001:
        warnings.append(diagnostic("SILENT", "analysis", "Peak below 0.0001", peak=peak))
    if peak > 1:
        warnings.append(
            diagnostic("PEAK_OVER_0DBFS", "analysis", "Peak exceeds full scale", peak=peak)
        )
    if tail_rms > 0.001:
        warnings.append(
            diagnostic("TAIL_ACTIVE", "analysis", "Tail RMS exceeds 0.001", tail_rms=tail_rms)
        )
    return metrics, warnings
