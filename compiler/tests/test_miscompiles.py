"""Programs that were once compiled wrongly. A random tester found them; each is reduced to a few lines, compiled and run in `emu bare`."""

import pytest

import aeon_run as ar
import clang_run as cu

pytestmark = [cu.needs_clang, ar.needs_all]

START = """void _start(void) { unsigned v = test(); volatile unsigned char *con = (void *)0xA0FF0000u;
  for (int i = 0; i < 4; i++) *con = (unsigned char)(v >> (8 * i));
  *(volatile unsigned *)0xA0FF0004u = 0; for (;;) ; }
"""

SWITCH_EXPECTED = 0
for _v in (1, 0x99EC22ED, 0x10000, 0):
    SWITCH_EXPECTED = (SWITCH_EXPECTED * 31 + _v) & 0xFFFFFFFF

# A divide guarded inside a loop must stay behind its guard: the chip (and `emu bare`) traps on a zero divisor.
GUARDED_DIVIDE = """typedef unsigned u32;
__attribute__((noinline)) static u32 f(u32 a, u32 b, u32 n) {
  u32 s = 0; for (u32 i = 0; i < n; i++) s += b ? (a + i) % 7u + a / b + (u32)((int)a / (int)b) : a; return s; }
volatile u32 va = 100, vb = 0, vn = 3;
static unsigned test(void) { return f(va, vb, vn); }
"""

# A lookup table ending in zeros goes to a mergeable string section, and its index is biased by an addend that leaves the
# table: the relocation must keep the symbol.
SWITCH_TABLE_ADDEND = """typedef unsigned u32; typedef int i32;
__attribute__((noinline)) static u32 sw(i32 s) {
  switch (s) { case 0x7ffffffd: return 0x99ec22edu; case 0x7ffffffe: return 0x10000u; case 0x7fffffff: return 0; }
  return 1; }
volatile i32 first = 0x7ffffffc;
static unsigned test(void) { u32 r = 0; for (i32 i = first;; i++) { r = r * 31u + sw(i); if (i == 0x7fffffff) return r; } }
"""

# 0.0 / 0.0 is a nan, and so is that times zero: InstCombine folded the division to a zero.
ZERO_OVER_ZERO = """volatile unsigned vz = 0;
__attribute__((noinline)) static double f(unsigned x) { return (0.0 / (double)(x & 1u)) * 0; }
static unsigned test(void) { double d = f(vz); return d != d; }
"""

CASES = {"guarded_divide": (GUARDED_DIVIDE, 300), "switch_table_addend": (SWITCH_TABLE_ADDEND, SWITCH_EXPECTED),
         "zero_over_zero": (ZERO_OVER_ZERO, 1)}


@pytest.mark.parametrize("level", ["O1", "Os", "O2"])
@pytest.mark.parametrize("name", sorted(CASES))
def test_case(tmp_path, name, level):
    src, expected = CASES[name]
    c = tmp_path / "t.c"
    c.write_text(src + START)
    cu.clang([f"-{level}", "-c", str(c), "-o", str(tmp_path / "t.o")])
    assert ar.run_objects(tmp_path, [tmp_path / "t.o"], "i32", 1) == [expected]
