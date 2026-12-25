"""Offline measurements on the exact float32 sequence used for export."""

import math

import numpy as np

from .protocol import Failure, diagnostic

WINDOW = 2048
HOP = 512
BATCH = 128
BAND_EDGES_HZ = (0, 30, 120, 500, 2000, 6000, 12000)
MAX_FFT_SECONDS = 4


def _db(value):
    return 20 * math.log10(value) if value else None


def _rms_windows(samples, sample_rate, window_ms):
    # Round absolute boundaries, not the window length. At 11025 Hz, for example,
    # consecutive 20 ms windows alternate between 221 and 220 frames.
    result = []
    start = 0
    step = sample_rate * window_ms
    while start < len(samples):
        end = min(len(samples), ((len(result) + 1) * step + 500) // 1000)
        segment = samples[start:end]
        energy = np.einsum("ij,ij->", segment, segment, dtype=np.float64)
        rms = math.sqrt(energy / segment.size)
        result.append(
            dict(
                start_frame=start,
                frames=end - start,
                start_ms=1000 * start / sample_rate,
                rms=rms,
                rms_dbfs=_db(rms),
            )
        )
        start = end
    return result


def details(samples: np.ndarray, sample_rate: int, window_ms: int) -> dict:
    """Additional analysis of the finite, nonempty samples validated by measure()."""
    if type(window_ms) is not int or not 1 <= window_ms <= 60000:
        raise ValueError("window_ms must be an integer from 1 to 60000")
    if samples.ndim == 1:
        samples = samples[:, None]
    frames, channels = samples.shape
    fft_frames = min(frames, MAX_FFT_SECONDS * sample_rate)
    edges = [hz for hz in BAND_EDGES_HZ if hz < sample_rate / 2]
    # First bin at or above each edge. Keep Nyquist in the final band.
    cuts = [(hz * fft_frames + sample_rate - 1) // sample_rate for hz in edges]
    cuts.append(fft_frames // 2 + 1)
    edges.append(sample_rate / 2)
    energy = np.zeros(len(cuts) - 1)
    peak, peak_frame, peak_channel = 0.0, None, None
    for start in range(0, frames, fft_frames):
        block = samples[start : start + fft_frames].astype(np.float64)
        # Row-major argmax selects the earliest frame, then the lowest channel.
        index = int(np.argmax(np.abs(block)))
        value = abs(block.flat[index])
        if value > peak:
            peak = value
            peak_frame = start + index // channels
            peak_channel = index % channels

        # Parseval: sum channel powers, never mix samples. Count both halves of
        # the real spectrum except DC and, for even lengths, the Nyquist bin.
        spectrum = np.fft.rfft(block, n=fft_frames, axis=0, norm="ortho")
        power = np.square(np.abs(spectrum)).sum(axis=1)
        power[1 : (fft_frames + 1) // 2] *= 2
        for i, (left, right) in enumerate(zip(cuts, cuts[1:])):
            energy[i] += power[left:right].sum()

    total = energy.sum()
    bands = []
    for low, high, amount in zip(edges, edges[1:], energy):
        mean_square = float(amount / samples.size)
        bands.append(
            dict(
                low_hz=low,
                high_hz=high,
                mean_square=mean_square,
                energy_fraction=float(amount / total) if total else None,
                rms_dbfs=_db(math.sqrt(mean_square)),
            )
        )
    return dict(
        peak_frame=peak_frame,
        peak_time_ms=1000 * peak_frame / sample_rate if peak_frame is not None else None,
        peak_channel=peak_channel,
        band_fft_frames=fft_frames,
        bands=bands,
        window_ms=window_ms,
        rms_windows=_rms_windows(samples, sample_rate, window_ms),
    )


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
