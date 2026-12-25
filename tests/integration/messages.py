"""Print raw Csound 7.0.0 message attributes for the minimal template."""

from pathlib import Path

from ggsynth_cli import csound7

templates = Path(csound7.__file__).parent / "templates"
with csound7.open_engine() as engine:
    lib, cs = engine.lib, engine.cs

    def dump(stage, rc):
        print(stage, rc)
        while lib.csoundGetMessageCnt(cs):
            print(hex(lib.csoundGetFirstMessageAttr(cs)), lib.csoundGetFirstMessage(cs))
            lib.csoundPopFirstMessage(cs)

    for opt in (b"-n", b"-d", b"-m0"):
        dump("option", lib.csoundSetOption(cs, opt))
    dump("compile", lib.csoundCompileOrc(cs, (templates / "main.orc").read_bytes(), 0))
    dump("score", lib.csoundEventString(cs, b"i 1 0 0.25\nf 0 61\n", 0))
    dump("start", lib.csoundStart(cs))
    dump("block", lib.csoundPerformKsmps(cs))
