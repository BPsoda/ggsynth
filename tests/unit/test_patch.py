import hashlib
import sys

import pytest

from ggsynth_cli import patch
from ggsynth_cli.protocol import Failure


@pytest.fixture
def source(tmp_path):
    directory = tmp_path / "中文 folder" / "Ping2"
    directory.mkdir(parents=True)
    patch.init(directory, directory.name)
    return directory


def test_snapshot_matches_files(source, tmp_path):
    (source / "assets").mkdir()
    (source / "assets" / "音符").write_bytes(b"\xff\x00")
    (source / "modules").mkdir()
    raw = (source / "main.orc").read_text(encoding="utf-8")
    (source / "main.orc").write_text(raw, encoding="utf-8", newline="\r\n")
    dest = tmp_path / "snapshot"
    records = patch.snapshot(source, dest)
    assert (dest / "modules").is_dir()
    assert [item["path"] for item in records] == ["assets/音符", *patch.ENTRIES]
    for item in records:
        data = (dest / item["path"]).read_bytes()
        assert data == (source / item["path"]).read_bytes()
        assert len(data) == item["size"]
        assert hashlib.sha256(data).hexdigest() == item["sha256"]
    spec = patch.load(dest)
    assert spec.name == "Ping2"
    assert spec.duration_ms == 350
    assert spec.probes == {"dry": "probe.dry"}
    assert spec.parameters["freq"]["unit"] == "Hz"


@pytest.mark.parametrize("name", ["1xy", "a" * 49, "中文", "a-b", "CLOCK$", "CON", "Nul", "Lpt1"])
def test_init_name(tmp_path, name):
    with pytest.raises(Failure, match="English") as exc:
        patch.init(tmp_path, name)
    assert exc.value.status == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("file", patch.ENTRIES)
def test_missing_entry(source, file):
    (source / file).unlink()
    with pytest.raises(Failure, match=file):
        patch.load(source)


_VALID = 'schema_version=1\nname="ping"\nduration_ms=350\n'


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        _VALID.replace("=1", "=true"),
        _VALID.replace("=1", "=1.0"),
        _VALID.replace("ping", "COM4"),
        *(_VALID.replace("350", n) for n in ("0", "-1", "60001", "true", "0.5")),
        _VALID + 'name="duplicate"',
        _VALID + "unknown=5",
        _VALID + "parameters=true",
        _VALID + "parameters.freq=8",
        _VALID + 'parameters.freq.kind="linear"',
        _VALID + "parameters.freq.default=0.5",
        _VALID + "parameters.freq.searchable=1",
        _VALID + "parameters.freq.unit=1",
        _VALID + "[parameters.Freq]\n[parameters.freq]",
        _VALID + 'probes.dry="probe.Dry"',
        _VALID + 'probes."a/b"="probe.a/b"',
        _VALID + 'probes.a="probe.a"\nprobes.A="probe.A"',
        _VALID + "\n".join(f'probes.a{i}="probe.a{i}"' for i in range(9)),
    ],
)
def test_manifest_validation(source, invalid):
    (source / "patch.toml").write_text(invalid, encoding="utf-8")
    with pytest.raises(Failure) as exc:
        patch.load(source)
    assert exc.value.status == 3
    assert exc.value.error["code"] == "MANIFEST_INVALID"


def test_manifest_no_parameters(source):
    (source / "patch.toml").write_text(_VALID, encoding="utf-8")
    assert patch.load(source) == patch.PatchSpec("ping", 350, {}, {})


def test_overlong_toml_integer(source):
    text = _VALID.replace("350", "9" * 5000)
    (source / "patch.toml").write_text(text, encoding="utf-8")
    with pytest.raises(Failure) as exc:
        patch.load(source)
    assert exc.value.error["code"] == "MANIFEST_INVALID"


def test_links_in_patch_and_path(source, tmp_path):
    external = tmp_path / "external"
    external.mkdir()
    link = source / "assets"
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(external), str(link))
    else:
        link.symlink_to(external, target_is_directory=True)
    with pytest.raises(Failure, match="Links"):
        patch.validate_path(link / "nested")
    with pytest.raises(Failure, match="Links"):
        patch.snapshot(source, tmp_path / "dest")


@pytest.mark.parametrize("component", ["AUX.wav", "COM9.foo.bar", "lpt²", "NUL", "nul:stream"])
def test_device_paths(tmp_path, component):
    with pytest.raises(Failure, match="Reserved"):
        patch.validate_path(tmp_path / component / "file")


@pytest.mark.parametrize("limit", ["MAX_FILES", "MAX_BYTES"])
def test_limits_before_worker(source, tmp_path, monkeypatch, limit):
    monkeypatch.setattr(patch, limit, 2)
    with pytest.raises(Failure) as exc:
        patch.snapshot(source, tmp_path / "dest")
    assert exc.value.status == 6
    assert exc.value.error["code"] == "RESOURCE_LIMIT"


@pytest.mark.parametrize(
    "data",
    [b"\xff", b"\x00", b'#include "../bad.udo"', b'a1 diskin2 "/outside"', b'a1 soundin "C:\\bad"'],
)
def test_bad_source(source, tmp_path, data):
    (source / "main.orc").write_bytes(data)
    with pytest.raises(Failure) as exc:
        patch.snapshot(source, tmp_path / "dest")
    assert exc.value.error["code"] in ("PATH_INVALID", "MANIFEST_INVALID")
