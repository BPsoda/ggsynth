"""Build an offline, project-relative Pages site from a verified release and native patches."""

import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "website"
CLI = Path(sys.executable).with_name("ggsynth.exe" if sys.platform == "win32" else "ggsynth")
SOUNDS = ("laser", "notice", "impact")


def run(*args):
    proc = subprocess.run([CLI, *args, "--json"], stdout=subprocess.PIPE, timeout=90)
    if proc.returncode:
        raise RuntimeError(proc.stdout.decode("utf-8"))
    return json.loads(proc.stdout)["data"]


def render(name, site, work):
    target = work / name
    run("render", ROOT / "examples" / name, "--strict", "-o", target)
    wav = target / "master.wav"
    data = run("analyze", wav, "--detailed")
    samples, sr = sf.read(wav, dtype="float32", always_2d=True)
    if sr != 48000 or samples.shape[1] != 2 or not 0.0001 < data["metrics"]["peak"] <= 1:
        raise ValueError(f"Unexpected gallery WAV: {name}")
    # Keep the original FLOAT master. The display uses per-bin peaks across both channels.
    shutil.copyfile(wav, site / f"{name}.wav")
    (site / f"{name}.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    peaks = [round(float(np.abs(part).max()), 6) for part in np.array_split(samples, 180)]
    return dict(
        peaks=peaks,
        peak=round(data["metrics"]["peak_dbfs"], 2),
        duration=len(samples) / sr,
        low=next(b for b in data["details"]["bands"] if b["low_hz"] == 30)["energy_fraction"],
        peak_ms=data["details"]["peak_time_ms"],
    )


def downloads(release, dest, version):
    dest.mkdir()
    wheel = f"ggsynth_cli-{version}-py3-none-any.whl"
    source = f"ggsynth_cli-{version}.tar.gz"
    names = {wheel, source, "ggsynth-skill.zip", "ggsynth-examples.zip"}
    lines = (release / "SHA256SUMS").read_text("ascii").splitlines()
    hashes = {name: digest for digest, name in (line.split() for line in lines)}
    if hashes.keys() != names or len(lines) != len(names):
        raise ValueError("Missing or unexpected release artifact")
    for name in names:
        shutil.copyfile(release / name, dest / name)
        with (dest / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != hashes[name]:
                raise ValueError(f"Checksum mismatch for {name}")
    shutil.copyfile(release / "SHA256SUMS", dest / "SHA256SUMS")
    return wheel, source


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.refs = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id":
                if value in self.ids:
                    raise ValueError(f"Duplicate id: {value}")
                self.ids.add(value)
            if key in {"href", "src"} and not value.startswith("https://"):
                self.refs.add(value)

    def verify(self, site):
        for url in self.refs:
            if url.startswith("#") and url[1:] in self.ids:
                continue
            if not url.startswith("/") and (site / url).is_file():
                continue
            raise ValueError(f"Broken or non-relative URL: {url}")


def build(release, out):
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Choose a new site directory: {out}")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    if subprocess.check_output([CLI, "--version"], text=True).strip() != f"ggsynth {version}":
        raise ValueError("The installed CLI must match the project version")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "site"
        stage.mkdir()
        wheel, source = downloads(release, stage / "downloads", version)
        for name in ("style.css", "app.js"):
            shutil.copyfile(WEB / name, stage / name)
        shutil.copyfile(ROOT / "skills/ggsynth/assets/ggsynth.png", stage / "ggsynth.png")
        for name in ("LICENSE", "NOTICE.md", "licenses/LGPL-2.1.txt"):
            dest = stage / name
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        # Linux render uses RENAME_NOREPLACE, unavailable on WSL's Windows mounts.
        # Only the final static site needs to be staged next to its destination.
        with tempfile.TemporaryDirectory(prefix="ggsynth-gallery-") as work:
            sounds = {name: render(name, stage, Path(work)) for name in SOUNDS}
        html = (WEB / "index.html").read_text("utf-8")
        for key, value in {
            "VERSION": version,
            "WHEEL": wheel,
            "SOURCE": source,
            "SOUNDS": json.dumps(sounds, separators=(",", ":"), allow_nan=False),
            "LOW": f"{sounds['impact']['low']:.2%}",
            "PEAK": f"{sounds['impact']['peak_ms']:.2f}",
        }.items():
            html = html.replace("{{" + key + "}}", value)
        if "{{" in html:
            raise ValueError("Unresolved site template variable")
        links = Links()
        links.feed(html)
        links.close()
        links.verify(stage)
        (stage / "index.html").write_text(html, encoding="utf-8", newline="\n")
        stage.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True, help="package_release.py output")
    parser.add_argument("--out", type=Path, required=True, help="new static site directory")
    args = parser.parse_args()
    build(args.release.absolute(), args.out.absolute())
    print(f"Verified site: {(args.out / 'index.html').resolve().as_uri()}")
