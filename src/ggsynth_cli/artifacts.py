"""WAV input, float32 export and reproducibility metadata."""

import hashlib
import json
import os
import platform
from pathlib import Path

import numpy as np
import soundfile as sf

from .analysis import details, measure
from .patch import valid_name
from .protocol import Failure


def _check_wave_header(path):
    # libsndfile can silently reduce its frame count to fit a truncated file.
    with path.open("rb") as file:
        header = file.read(12)
        size = os.fstat(file.fileno()).st_size
    if header[:4] not in (b"RIFF", b"RIFX") or header[8:] != b"WAVE":
        raise Failure(3, "AUDIO_FORMAT", "analyze", "Expected a WAV header")
    endian = "little" if header[:4] == b"RIFF" else "big"
    if int.from_bytes(header[4:8], endian) + 8 > size:
        raise Failure(3, "AUDIO_FORMAT", "analyze", "Truncated WAV file")


def analyze(path: Path, *, window_ms: int | None = None) -> tuple[dict, list[dict]]:
    """Validate the container and duration before allocating a decode buffer."""
    if not path.is_file():
        raise Failure(2, "PATH_INVALID", "analyze", "Expected a WAV file", path=str(path))
    try:
        _check_wave_header(path)
        with sf.SoundFile(path) as source:
            audio = dict(
                sample_rate=source.samplerate, channels=source.channels, frames=source.frames
            )
            if (
                source.format not in ("WAV", "WAVEX")
                or source.subtype not in ("PCM_16", "PCM_24", "FLOAT")
                or source.channels not in (1, 2)
                or not 8000 <= source.samplerate <= 192000
                or not 0 < source.frames <= 60 * source.samplerate
            ):
                raise Failure(
                    3,
                    "AUDIO_FORMAT",
                    "analyze",
                    "Expected 1–2 channel PCM16, PCM24 or float32 WAV, 8–192 kHz, up to 60 s",
                    format=source.format,
                    subtype=source.subtype,
                    **audio,
                )
            samples = source.read(source.frames, dtype="float32", always_2d=True)
            if len(samples) != source.frames:
                raise Failure(3, "AUDIO_FORMAT", "analyze", "Truncated WAV data", **audio)
    except sf.SoundFileError as exc:
        raise Failure(3, "AUDIO_FORMAT", "analyze", str(exc), path=str(path)) from exc
    except OSError as exc:
        raise Failure(6, "IO_ERROR", "analyze", str(exc), path=str(path)) from exc
    metrics, warnings = measure(samples, audio["sample_rate"])
    data = dict(audio=audio, metrics=metrics)
    if window_ms is not None:
        data["details"] = details(samples, audio["sample_rate"], window_ms)
    return data, warnings


def _export(path, samples):
    channels = samples.shape[1] if samples.ndim == 2 else 1
    with sf.SoundFile(path, "x", 48000, channels, subtype="FLOAT", format="WAV") as dest:
        dest.write(samples)
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return dict(path=path.name, size=path.stat().st_size, sha256=digest)


def write_run(out: Path, master: np.ndarray, taps: dict, record: dict) -> list[str]:
    """Write into a fresh staging directory. Publication belongs to the parent."""
    if not all(valid_name(alias) for alias in taps):
        raise Failure(2, "PATH_INVALID", "export", "Invalid probe filename")
    try:
        outputs = [_export(out / "master.wav", master)]
        for alias in sorted(taps):
            outputs.append(_export(out / f"probe.{alias}.wav", taps[alias]))
        plugin_dir = os.environ.get("OPCODE7DIR64")
        run = dict(
            record,
            outputs=outputs,
            platform=dict(
                system=platform.system(), release=platform.release(), machine=platform.machine()
            ),
            plugin_config=dict(
                OPCODE7DIR64=hashlib.sha256(os.fsencode(plugin_dir)).hexdigest()
                if plugin_dir
                else None
            ),
        )
        with (out / "run.json").open("x", encoding="utf-8", newline="\n") as file:
            json.dump(run, file, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
            file.write("\n")
    except (sf.SoundFileError, OSError) as exc:
        raise Failure(6, "IO_ERROR", "export", str(exc)) from exc
    return [item["path"] for item in outputs] + ["run.json"]
