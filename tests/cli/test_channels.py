"""A17. Exercise the declared channel list from a real Csound 7 engine."""

import pytest


def _patch(ping, declarations="", metadata=""):
    (ping / "patch.toml").write_text(
        'schema_version = 1\nname = "ping"\nduration_ms = 350\n' + metadata,
        encoding="utf-8",
    )
    (ping / "main.orc").write_text(
        "sr = 48000\nksmps = 64\nnchnls = 1\n0dbfs = 1\n"
        f"{declarations}\n"
        "instr 1\n  aTone poscil 0.1, 440\n  out aTone\nendin\n",
        encoding="utf-8",
    )


def test_no_channels(invoke, ping):
    _patch(ping)
    info = invoke("inspect", ping)["data"]
    assert info["parameters"] == info["probes"] == {}
    result = invoke("render", ping, "-o", "bare")["data"]
    assert result["resolved_params"] == {}
    assert result["metrics"]["peak"] == pytest.approx(0.1, abs=1e-4)


def test_internal_buses_and_unlisted_outputs(invoke, ping):
    _patch(
        ping,
        'chn_k "internal", 3, 2, 0.5, 0, 1\n'
        'chn_k "meter", 2\n'
        'chn_a "probe.hidden", 2\n'
        'chn_k "amount", 1, 2, 0.5, 0, 1',
    )
    info = invoke("inspect", ping)["data"]
    assert list(info["parameters"]) == ["amount"]
    assert info["parameters"]["amount"] == dict(
        kind="linear", min=0, max=1, default=0.5, searchable=True, unit=None, description=""
    )
    assert info["probes"] == {}
    invoke("render", ping, "--probe", "hidden", "-o", "bad", status=3, code="PROBE_UNKNOWN")
    assert not (ping.parent / "bad").exists()


def test_unknown_key_precedes_engine_loading(invoke, ping):
    manifest = ping / "patch.toml"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(
        text.replace("[parameters.freq]", "[parameters.freq]\nmin = 110"), encoding="utf-8"
    )
    result = invoke(
        "inspect",
        ping,
        status=3,
        code="MANIFEST_INVALID",
        env={"GGSYNTH_CSOUND_LIB": str(ping.parent / "missing")},
    )
    assert result["errors"][0]["stage"] == "manifest"
    assert result["errors"][0]["context"]["key"] == "min"


@pytest.mark.parametrize(
    "declaration",
    ["", 'chn_k "probe.dry", 2', 'chn_a "probe.dry", 1', 'chn_a "probe.dry", 3'],
)
def test_missing_or_wrong_probe(invoke, ping, declaration):
    _patch(ping, declaration, '[probes]\ndry = "probe.dry"\n')
    error = invoke("inspect", ping, status=3, code="CHANNEL_INVALID")["errors"][0]
    assert error["stage"] == "channels"
    assert error["context"]["name"] == "probe.dry"


@pytest.mark.parametrize(
    ("declaration", "metadata"),
    [
        ('chn_k "knob", 1', ""),
        ('chn_k "knob", 1, 2, 0, 0, 0', ""),
        ('chn_k "knob", 3', '[parameters.knob]\nunit = "Hz"'),
        ("", '[parameters.knob]\nunit = "Hz"'),
    ],
)
def test_missing_or_invalid_input(invoke, ping, declaration, metadata):
    _patch(ping, declaration, metadata)
    error = invoke("inspect", ping, status=3, code="CHANNEL_INVALID")["errors"][0]
    assert error["stage"] == "channels"
    assert error["context"]["name"] == "knob"


@pytest.mark.parametrize("hints", ["2, 10, 0, 1", "3, 0.5, 0, 1"])
def test_native_hint_rejection_precedes_channel_list(invoke, ping, hints):
    _patch(ping, f'chn_k "knob", 1, {hints}')
    error = invoke("inspect", ping, status=4, code="START_FAILED")["errors"][0]
    assert error["stage"] == "start"
    assert error["context"]["return_code"] == -1
    assert "invalid channel parameters" in error["context"]["native_log"]


def test_engine_integer_hint_and_cli_override(invoke, ping):
    # 7000 normalizes 0.5 to 0 before csoundListChannels. The CLI must validate
    # user input itself, before it reaches the native channel setter.
    _patch(ping, 'chn_k "knob", 1, 1, 0.5, 0, 2')
    knob = invoke("inspect", ping)["data"]["parameters"]["knob"]
    assert (knob["kind"], knob["default"]) == ("integer", 0)
    invoke("render", ping, "--set", "knob=0.5", "-o", "bad", status=3, code="PARAM_TYPE")
    assert not (ping.parent / "bad").exists()
