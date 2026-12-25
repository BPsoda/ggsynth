"""Probe diskin2 with UTF-8 filenames, directly through libcsound.

Run with python tests/integration/unicode_asset.py. Both filenames refer to
identical PCM16 data in a fresh working directory. Exit 1 if either fails.
"""

from contextlib import chdir
import json
import locale
from pathlib import Path
import platform
import tempfile

import numpy as np
import soundfile as sf

from ggsynth_cli.csound7 import open_engine
from ggsynth_cli.protocol import Failure


def probe(filename):
    orc = (
        "sr=48000\nksmps=64\nnchnls=1\n0dbfs=1\n"
        f'instr 1\n  aIn diskin2 "assets/{filename}", 1\n  out aIn\nendin\n'
    )
    with open_engine() as engine:
        result = dict(file=filename, **engine.info)
        try:
            engine.start(orc.encode("utf-8"), b"i 1 0 0.1\n")
            engine.audio()
            samples, _ = engine.block(1, {})
            result["peak"] = float(np.max(np.abs(samples)))
        except Failure as exc:
            result["error"] = exc.error
        return result


def main():
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
        assets = Path("assets")
        assets.mkdir()
        sf.write(assets / "input.wav", np.full(4800, 0.25), 48000, subtype="PCM_16")
        (assets / "音符.wav").write_bytes((assets / "input.wav").read_bytes())
        cases = [probe("input.wav"), probe("音符.wav")]
    report = dict(system=platform.system(), locale_encoding=locale.getencoding(), results=cases)
    print(json.dumps(report, indent=2))
    return int(any(case.get("peak") != 0.25 for case in cases))


if __name__ == "__main__":
    raise SystemExit(main())
