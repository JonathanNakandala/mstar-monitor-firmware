"""The floating point part of aeon_rt.ll is what our clang makes of softfloat.c, and the runtime has the functions it needs."""
import re

import aeon_run as ar
import gen_rt_fp
from clang_run import needs_clang


@needs_clang
def test_the_floating_point_part_is_up_to_date(monkeypatch):
    monkeypatch.setattr(gen_rt_fp, "CLANG", ar.CLANG)
    part = ar.RUNTIME_LL.read_text().split(gen_rt_fp.BEGIN)[1].split(gen_rt_fp.END)[0].lstrip("\n")
    assert part == gen_rt_fp.generate()


def test_every_function_is_defined_once():
    names = re.findall(r"^define [^@]*@(\w+)\(", ar.RUNTIME_LL.read_text(), flags=re.M)
    assert len(names) == len(set(names))
    assert {"__addsf3", "__muldf3", "__divdf3", "__floatdisf", "__fixdfdi", "__muldi3", "__divdi3", "__umulhisi3"} <= set(names)
