from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ggsynth_cli.csound7 import _bind, _startup_notice
from ggsynth_cli.protocol import Failure


@pytest.mark.parametrize("version,width", [(6180, 8), (7001, 8), (7000, 4)])
def test_guard_precedes_render_api_binding(version, width):
    lib = SimpleNamespace(
        csoundGetVersion=Mock(return_value=version), csoundGetSizeOfMYFLT=Mock(return_value=width)
    )
    with pytest.raises(Failure) as raised:
        _bind(lib)
    assert raised.value.error["code"] == "ABI_UNSUPPORTED"
    assert raised.value.error["context"] == {"version": version, "sample_bytes": width}


def test_startup_exceptions_are_narrow():
    banner = b"--Csound version 7.0 (double samples) Oct 21 2026\n[commit: none]\n"
    assert _startup_notice("start", banner)
    assert not _startup_notice("start", banner + b"init error")
    assert not _startup_notice("render", banner)
    assert not _startup_notice("compile", b"using callback interface\nerror\n")
