import hashlib
import importlib.util
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools/package_release.py"
spec = importlib.util.spec_from_file_location("package_release", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def test_tag_and_source_must_match_project_version(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nname="ggsynth-cli"\nversion="2.3.4"')
    init = tmp_path / "src/ggsynth_cli/__init__.py"
    init.parent.mkdir(parents=True)
    init.write_text('__version__ = "2.3.4"')
    assert release.distribution("v2.3.4") == "ggsynth_cli-2.3.4"
    with pytest.raises(ValueError, match="tag"):
        release.package(tmp_path / "out", "v2.3.5")
    init.write_text('__version__ = "2.3.5"')
    with pytest.raises(ValueError, match="__version__"):
        release.package(tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_reject_missing_files_and_accidental_binaries():
    with pytest.raises(ValueError, match="NOTICE.md"):
        release.verify({"LICENSE"}, ["LICENSE", "NOTICE.md"])
    for name in ["master.WAV", "csound7_64.dll", "libcsound64.so.7.0", "run.json"]:
        with pytest.raises(ValueError, match="unexpected"):
            release.verify({f"examples/echo/{name}"}, [])


def test_release_contents_and_no_overwrite(tmp_path, monkeypatch):
    def build(stage, dist, examples):
        (stage / f"{dist}.whl").write_bytes(b"wheel")
        (stage / f"{dist}.tar.gz").write_bytes(b"sdist")

    monkeypatch.setattr(release, "build_python", build)
    out = tmp_path / "out"
    release.package(out)
    with zipfile.ZipFile(out / "ggsynth-skill.zip") as archive:
        assert archive.read("ggsynth/assets/ggsynth.png").startswith(b"\x89PNG\r\n\x1a\n")
        assert {"ggsynth/SKILL.md", "ggsynth/agents/openai.yaml", "ggsynth/LICENSE"} <= set(
            archive.namelist()
        )
    with zipfile.ZipFile(out / "ggsynth-examples.zip") as archive:
        expected = {f"examples/{name}/patch.toml" for name in release.EXAMPLES}
        assert expected <= set(archive.namelist())
        assert set(release.LICENSES) <= set(archive.namelist())
    sums = (out / "SHA256SUMS").read_bytes()
    assert len(sums.splitlines()) == 4 and b"\r" not in sums
    for line in sums.decode("ascii").splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    with pytest.raises(FileExistsError):
        release.package(out)
    assert (out / "SHA256SUMS").read_bytes() == sums
