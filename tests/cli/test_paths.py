"""A12 and A14. Reproducibility, native relative paths and publication."""

import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from conftest import CLI


def _inventory(root):
    records = []
    for path in root.rglob("*"):
        if path.is_file():
            raw = path.read_bytes()
            records.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "size": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    records.sort(key=lambda item: item["path"])
    canonical = json.dumps(records, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return records, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_a12_template_rerun_and_asset_hash(invoke, ping, tmp_path):
    # Include an unused asset to isolate the hash change from the synthesized sound.
    asset = ping / "assets" / "音符 1.wav"
    asset.parent.mkdir()
    sf.write(asset, np.full(128, 0.25), 48000, subtype="PCM_16")
    hashes = []
    samples = []
    for label in ("first", "second", "changed"):
        if label == "changed":
            sf.write(asset, np.full(128, 0.5), 48000, subtype="PCM_16")
        expected, digest = _inventory(ping)
        data = invoke("render", ping, "--set", "freq=660", "-o", label)["data"]
        output = tmp_path / label
        record = json.loads((output / "run.json").read_bytes())
        assert record["inputs"] == expected
        assert record["patch_hash"] == data["patch_hash"] == digest
        assert _inventory(ping) == (expected, digest)
        hashes.append(digest)
        samples.append(sf.read(output / "master.wav", dtype="float32")[0])
    assert hashes[0] == hashes[1] != hashes[2]
    np.testing.assert_array_equal(samples[0], samples[1])
    np.testing.assert_array_equal(samples[0], samples[2])
    before = _inventory(tmp_path / "first")
    invoke("render", ping, "-o", "first", status=2, code="OUTPUT_EXISTS")
    assert _inventory(tmp_path / "first") == before


@pytest.mark.parametrize("existing", ["empty", "nonempty", "file"])
def test_existing_output_never_replaced(invoke, ping, tmp_path, existing):
    dest = tmp_path / "existing"
    if existing == "file":
        dest.write_bytes(b"keep")
    else:
        dest.mkdir()
        if existing == "nonempty":
            (dest / "master.wav").write_bytes(b"keep")
    before = _inventory(tmp_path)
    invoke("init", dest, status=2, code="OUTPUT_EXISTS")
    invoke("render", ping, "-o", dest, status=2, code="OUTPUT_EXISTS")
    assert dest.exists() and _inventory(tmp_path) == before


def test_concurrent_publication(ping, tmp_path):
    def render(level):
        proc = subprocess.run(
            [CLI, "render", ping, "-o", "same", "--set", f"level={level}", "--json"],
            cwd=tmp_path,
            capture_output=True,
            timeout=60,
        )
        return proc.returncode, level, json.loads(proc.stdout)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(render, (0.25, 0.5)))
    (success, level, winner), (failure, _, loser) = results
    assert (success, failure) == (0, 2), results
    assert winner["ok"] and not loser["ok"]
    assert loser["errors"][0]["code"] == "OUTPUT_EXISTS"
    output = tmp_path / "same"
    assert set(tmp_path.iterdir()) == {ping, output}
    assert {path.name for path in output.iterdir()} == {"master.wav", "run.json"}
    record = json.loads((output / "run.json").read_bytes())
    assert record["resolved_params"]["level"] == level
    assert record["metrics"] == winner["data"]["metrics"]
    assert np.max(np.abs(sf.read(output / "master.wav")[0])) == pytest.approx(level, abs=0.001)


def test_reject_output_inside_patch(invoke, ping):
    before = _inventory(ping)
    invoke("render", ping, "-o", ping / "new" / "take", status=2, code="PATH_INVALID")
    assert not (ping / "new").exists()
    assert _inventory(ping) == before


def _link_dir(link, target):
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_reject_links_in_source_and_output(invoke, ping, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "alias"
    _link_dir(link, outside)
    invoke("render", ping, "-o", link / "take", status=2, code="PATH_INVALID")
    invoke("render", ping, "-o", link / ".." / "take", status=2, code="PATH_INVALID")
    assert not (tmp_path / "take").exists()
    _link_dir(ping / "assets", outside)
    invoke("inspect", ping, status=2, code="PATH_INVALID")
    assert not list(outside.iterdir())


def _with_asset(invoke, tmp_path, asset_name):
    patch = tmp_path / "声音 工程" / "Ping"
    invoke("init", patch.relative_to(tmp_path))
    (patch / "modules").mkdir()
    (patch / "assets").mkdir()
    sf.write(patch / "assets" / asset_name, np.full(4800, 0.25), 48000, subtype="PCM_16")
    sources = {
        "patch.toml": 'schema_version=1\nname="Ping"\nduration_ms=120\n',
        "events.sco": "i 1 0 0.1\n",
        "modules/增益.udo": "opcode Half, a, a\n  aIn xin\n  xout aIn * 0.5\nendop\n",
        "main.orc": (
            "sr=48000\nksmps=64\nnchnls=1\n0dbfs=1\n"
            '#include "modules/增益.udo"\n'
            "instr 1\n"
            f'  aIn diskin2 "assets/{asset_name}", 1\n'
            "  aOut Half aIn\n  out aOut\nendin\n"
        ),
    }
    for name, text in sources.items():
        (patch / name).write_text(text, encoding="utf-8", newline="\r\n")
    return patch


@pytest.mark.parametrize("filename", ["input sample.wav", "音符.wav"])
def test_a14_crlf_native_include_and_sample_from_different_cwds(invoke, tmp_path, filename):
    patch = _with_asset(invoke, tmp_path, filename)
    other = tmp_path / "另一 工作目录"
    other.mkdir()
    digest = _inventory(patch)[1]
    for cwd in (tmp_path, other):
        result = invoke("render", os.path.relpath(patch, cwd), "-o", "成品 01", cwd=cwd)["data"]
        output = cwd / "成品 01"
        assert Path(result["output_dir"]) == output
        assert result["patch_hash"] == digest
        assert _inventory(patch)[1] == digest
        if os.name == "nt" and filename.encode().decode("mbcs", "replace") != filename:
            record = json.loads((output / "run.json").read_bytes())
            assert record["asset_aliases"] == result["asset_aliases"]
            assert f"assets/{filename}" in record["asset_aliases"]
        samples, sr = sf.read(output / "master.wav")
        assert sr == 48000 and len(samples) == 5760
        np.testing.assert_array_equal(samples[:4800], 0.125)
        np.testing.assert_array_equal(samples[4800:], 0)


def test_compatibility_alias_collision_never_overwrites(invoke, tmp_path):
    filename = "音符.wav"
    patch = _with_asset(invoke, tmp_path, filename)
    alias = filename.encode().decode("mbcs", "replace") if os.name == "nt" else filename
    if alias != filename:
        (patch / "assets" / alias).write_bytes(b"preserve me")
    original = _inventory(patch)
    if alias != filename:
        invoke("inspect", patch, status=2, code="PATH_INVALID")
    else:
        assert "asset_aliases" not in invoke("inspect", patch)["data"]
    assert original == _inventory(patch)
