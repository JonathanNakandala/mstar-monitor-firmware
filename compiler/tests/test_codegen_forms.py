"""Constants, masks done by shifts, the 16-bit instructions, loops that move a pointer, and the order of the two words of a volatile
64-bit access. Behaviour is compared with a model in Python in `emu bare`; the forms are read from the disassembly."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

import aeon_run as ar
from test_codegen_branches import compile_to, disasm

M = 0xFFFFFFFF
needs_all = ar.needs_all
VALUES = [0, 1, 0x80, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000, 0x12345678, 0xDEADBEEF, M]
# every constant form and its edges: bt.movi, bn.addi, bn.ori, bg.addi, bg.ori, bt.movhi, bg.movhi, two-instruction builds
CONSTANTS = [0, 15, -16, 16, -17, 127, -128, 128, 255, 256, -129, 32767, -32768, 32768, 65535, 0x10000, 0x1F0000, 0x200000, 0x103380,
             0x1234005A, 0x12345678, -32769, 0x7FFFFFFF, -0x80000000]
MASKS = [0xFFFFFFF0, 0xFFFF0000, 0xFFFFFE00, 0x80000000, 0x000001FF, 0x007FFFFF, 0x1FFFFFFC, 0x00FFFFFE, 0x0000FFF0, 0x00FFFE00, 0xFFFC]


@needs_all
@pytest.mark.parametrize("c", CONSTANTS)
def test_constant_forms_build_the_value(c, tmp_path):
    ir = f"define i32 @f(i32 %a) nounwind {{\n  %r = xor i32 %a, {c}\n  ret i32 %r\n}}\n"
    ar.run_vectors(tmp_path, ir, "f", ["i32"], "i32", [(v,) for v in VALUES], lambda a: (a ^ c) & M)


@needs_all
@pytest.mark.parametrize("mask", MASKS)
@pytest.mark.parametrize("shift", [None, ("lshr", 3), ("shl", 1), ("shl", 9)])
def test_masks_behave_with_and_without_a_shift_below(mask, shift, tmp_path):
    op = f"  %s = {shift[0]} i32 %a, {shift[1]}\n" if shift else "  %s = add i32 %a, 0\n"
    ir = f"define i32 @f(i32 %a) nounwind {{\n{op}  %r = and i32 %s, {mask - (1 << 32) if mask >> 31 else mask}\n  ret i32 %r\n}}\n"

    def model(a):
        if shift:
            a = a >> shift[1] if shift[0] == "lshr" else (a << shift[1]) & M
        return a & mask

    ar.run_vectors(tmp_path, ir, "f", ["i32"], "i32", [(v,) for v in VALUES], model)


@needs_all
def test_a_wide_low_clearing_mask_is_two_shifts(tmp_path):
    d = disasm(compile_to(tmp_path, "define i32 @f(i32 %a) nounwind {\n  %r = and i32 %a, -512\n  ret i32 %r\n}\n", "p"))
    assert "bn.srli" in d and "bn.slli" in d and "movhi" not in d, d


@needs_all
def test_two_operand_forms_are_used_and_the_stack_pointer_keeps_the_three_byte_add(tmp_path):
    ir = """declare void @g()
define i32 @f(i32 %a, i32 %b) nounwind {
  call void @g()
  ret i32 %a
}
define i32 @h(i32 %a, i32 %b) nounwind {
  %x = add i32 %a, %b
  %y = add i32 %x, 3
  ret i32 %y
}
"""
    d = disasm(compile_to(tmp_path, ir, "p"))
    assert "bt.add" in d and "bt.addi" in d, d
    assert not re.search(r"bt\.addi\s+r1,", d), d


LOOP = """void *fill(unsigned char *p, int c, unsigned n) { while (n--) *p++ = c; return p; }
void zero8(unsigned *p) { for (unsigned i = 0; i < 8; i++) p[i] = 0; }
"""


def clang() -> Path:
    return ar.BIN / "clang"


def compile_c(tmp: Path, source: str) -> str:
    (tmp / "c.c").write_text(source)
    subprocess.run([str(clang()), "-target", "aeon-unknown-elf", "-maeon-board=dell-up2718q", "-ffreestanding", "-fno-builtin", "-Os",
                    "-c", str(tmp / "c.c"), "-o", str(tmp / "c.o")], check=True, capture_output=True, text=True)
    return disasm(tmp / "c.o")


@needs_all
@pytest.mark.skipif(not clang().exists(), reason="clang is not built")
def test_loops_advance_a_pointer_after_the_access(tmp_path):
    d = compile_c(tmp_path, LOOP)
    assert not re.search(r"bt\.mov\s+r\d+,r7", d), d          # no copy of a pre-incremented pointer
    assert not re.search(r"b[nt]\.add\s+r\d+,r3,r\d+", d), d  # no base + index address in the store loops


def calls_of(d: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(3) or "0x0") for m in re.finditer(r"\b(lwz|sw)\s+(?:(\S+?)\((r\d+)\),)?", d)]


@needs_all
@pytest.mark.skipif(not clang().exists(), reason="clang is not built")
@pytest.mark.parametrize("ctype", ["unsigned long long", "double"])
def test_volatile_64_bit_access_is_low_word_first(ctype, tmp_path):
    d = compile_c(tmp_path, f"void copy({ctype} volatile *to, {ctype} volatile *from) {{ *to = *from; }}\n")
    loads = re.findall(r"b[ng]\.lwz\s+r\d+,(\S+?)\(r4\)", d)
    stores = re.findall(r"b[ng]\.sw\s+(\S+?)\(r3\),", d)
    assert [int(x, 0) for x in loads] == [0, 4], d
    assert [int(x, 0) for x in stores] == [0, 4], d


SQUARES = "unsigned f(unsigned n) { unsigned s = 0, i; for (i = 1; i <= n; i++) s += i * i; return s; }\n"


@needs_all
@pytest.mark.skipif(not clang().exists(), reason="clang is not built")
@pytest.mark.parametrize("extra,helper", [([], True), (["-mllvm", "-replexitval=never"], False)])
def test_a_counting_loop_becomes_its_closed_form_unless_the_user_keeps_it(extra, helper, tmp_path):
    """LLVM's default is kept (the closed form calls __muldi3; fewer instructions executed, more bytes)."""
    (tmp_path / "c.c").write_text(SQUARES)
    subprocess.run([str(clang()), "-target", "aeon-unknown-elf", "-maeon-board=dell-up2718q", "-Os", *extra, "-c", str(tmp_path / "c.c"),
                    "-o", str(tmp_path / "c.o")], check=True, capture_output=True, text=True)
    nm = subprocess.run([str(clang().parent / "llvm-nm"), str(tmp_path / "c.o")], check=True, capture_output=True, text=True).stdout
    assert ("__muldi3" in nm) is helper, nm
