"""Build and verify the four downloadable artifacts for a ggsynth release."""

import argparse
import hashlib
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
LICENSES = ("LICENSE", "NOTICE.md", "licenses/LGPL-2.1.txt")
PATCH = ("main.orc", "events.sco", "patch.toml")
EXAMPLES = {"ping", "echo", "feedback", "laser", "impact", "notice"}
SKILL = ("ggsynth/SKILL.md", "ggsynth/agents/openai.yaml", "ggsynth/assets/ggsynth.png")
EXCLUDED = set(
    ".dll .so .dylib .bundle .exe .lib .a .pyd .pyc .whl .zip .gz "
    ".wav .wave .aif .aiff .flac .ogg .opus .mp3 .m4a .au .caf".split()
)


def distribution(tag):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    version = project["version"]
    declared = runpy.run_path(str(ROOT / "src/ggsynth_cli/__init__.py"))["__version__"]
    if declared != version:
        raise ValueError(f"__version__ {declared} disagrees with pyproject.toml {version}")
    if tag is not None and tag != f"v{version}":
        raise ValueError(f"tag {tag!r} does not match v{version}")
    return f"{project['name'].replace('-', '_')}-{version}"


def verify(files, required):
    for name in files:
        path = PurePosixPath(name.lower())
        # suffixes also catches versioned shared libraries such as libcsound64.so.7.0.
        if EXCLUDED.intersection(path.suffixes) or path.name in {
            "csound",
            "csound64",
            "run.json",
            "sweep.json",
        }:
            raise ValueError(f"unexpected release content: {name}")
    missing = sorted(set(required) - files)
    if missing:
        raise ValueError(f"missing release content: {', '.join(missing)}")


def build_python(stage, dist, examples):
    uv = shutil.which("uv") or ROOT / ".venv" / (
        "Scripts/uv.exe" if sys.platform == "win32" else "bin/uv"
    )
    subprocess.run([uv, "build", "--no-create-gitignore", "--out-dir", stage], cwd=ROOT, check=True)
    wheel = stage / f"{dist}-py3-none-any.whl"
    sdist = stage / f"{dist}.tar.gz"
    if set(stage.iterdir()) != {wheel, sdist}:
        raise ValueError(f"expected only {wheel.name} and {sdist.name} from uv build")

    templates = [f"ggsynth_cli/templates/{name}" for name in PATCH]
    with zipfile.ZipFile(wheel) as archive:
        required = {name: f"src/{name}" for name in templates}
        required.update({f"{dist}.dist-info/licenses/{name}": name for name in LICENSES})
        verify(set(archive.namelist()), required)
        for name, source in required.items():
            if archive.read(name) != (ROOT / source).read_bytes():
                raise ValueError(f"wheel file differs from source: {name}")

    with tarfile.open(sdist) as archive:
        docs = [p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").rglob("*.md")]
        required = ["README.md", "pyproject.toml", *LICENSES, *docs, *examples]
        required.extend(f"src/{name}" for name in templates)
        required.extend(f"skills/{name}" for name in SKILL)
        verify({m.name for m in archive if m.isfile()}, [f"{dist}/{name}" for name in required])


def bundle(output, files):
    with zipfile.ZipFile(output, "x") as archive:
        for name, source in sorted(files.items()):
            # Fixed timestamps and permissions keep archive hashes independent of checkout time.
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, (ROOT / source).read_bytes(), zipfile.ZIP_DEFLATED)


def package(out, tag=None):
    dist = distribution(tag)
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"output already exists: {out}")
    patches = {p.parent.name for p in (ROOT / "examples").glob("*/patch.toml")}
    if missing := EXAMPLES - patches:
        raise ValueError(f"missing example patches: {', '.join(sorted(missing))}")
    examples = [f"examples/{patch}/{name}" for patch in sorted(patches) for name in PATCH]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "release"
        stage.mkdir()
        build_python(stage, dist, examples)
        skill = {name: f"skills/{name}" for name in SKILL}
        skill.update({f"ggsynth/{name}": name for name in LICENSES})
        bundle(stage / "ggsynth-skill.zip", skill)
        bundle(stage / "ggsynth-examples.zip", {name: name for name in [*examples, *LICENSES]})
        sums = []
        for file in sorted(stage.iterdir()):
            with file.open("rb") as stream:
                sums.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {file.name}\n")
        (stage / "SHA256SUMS").write_text("".join(sums), encoding="ascii", newline="\n")
        stage.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new release directory")
    parser.add_argument("--tag", help="verify a release tag against the project version")
    args = parser.parse_args()
    try:
        package(args.out.absolute(), args.tag)
    except (
        OSError,
        ValueError,
        subprocess.CalledProcessError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as exc:
        parser.error(str(exc))
    print(f"Verified release written to {args.out.absolute()}")
