"""Each program in programs/ prints its results through emit(). It is built by our clang and run in `emu bare`, built by the C compiler of
this computer and run there, and the two lists of values must be the same.

The ABI keeps the stack pointer 4-aligned, so every program runs once with r1 at 8 and once at 4 modulo 8.
"""
import json
import re
import shutil
import subprocess

import aeon_run as ar
import clang_run
import pytest

HOST_CC = shutil.which("clang") or shutil.which("cc")
pytestmark = [pytest.mark.skipif(not clang_run.available, reason="the compiler (compiler/llvm_build.py) or the emulator is not built"),
              pytest.mark.skipif(HOST_CC is None, reason="no C compiler for this computer")]
PROGRAMS = ar.HERE / "programs"
NAMES = sorted(p.stem for p in PROGRAMS.glob("[0-9]*.c"))
LEVELS = ("O0", "O1", "O2", "Os")
REFUSED = {"32_vla_alloca", "35_atomic", "36_label_values"}  # not supported, see docs/tools/compiler.md
NOT_LINKED = {("34_complex", "O0")}  # without optimisation it calls __muldc3, which the runtime does not have
NO_HOST = "/* host: skip"  # a program about 32-bit pointers and long
STACKS = (0x800000, 0x7FFFFC)
SHIM = """#define CON (*(volatile unsigned char *)0xA0FF0000u)
#define EXIT (*(volatile unsigned *)0xA0FF0004u)
volatile unsigned v_cell;
volatile unsigned long long v64_cell;
void emit(unsigned v) { int i; for (i = 0; i < 4; i++) CON = (unsigned char)(v >> (8 * i)); }
void test(void);
void _start(void) { test(); EXIT = 0; for (;;) ; }
"""
HOST_SHIM = """#include <stdio.h>
volatile unsigned v_cell;
volatile unsigned long long v64_cell;
void emit(unsigned v) { printf("%08x\\n", v); }
void test(void);
int main(void) { test(); return 0; }
"""


def ours(tmp, name: str, level: str) -> list[list[int]]:
    """The values of the program, once per stack pointer."""
    (tmp / "shim.c").write_text(SHIM)
    objs = [tmp / "p.o", tmp / "shim.o"]
    for src, obj, lv in ((PROGRAMS / f"{name}.c", objs[0], level), (tmp / "shim.c", objs[1], "O1")):
        r = clang_run.cc(src, obj, lv, ["-I", str(PROGRAMS), "-w"])
        assert r.returncode == 0, clang_run.reason(r.stderr)
    (tmp / "p.ld").write_text(ar.LD_SCRIPT)
    libs = clang_run.libc_objs(tmp)
    subprocess.run([ar.LLD, "-m", "aeonelf", "-nostdlib", "-T", tmp / "p.ld", "-o", tmp / "p.elf", *objs, *libs, ar.runtime_obj()], check=True)
    runs = []
    for sp in STACKS:
        out = subprocess.run([ar.EMU, "bare", tmp / "p.elf", "--sp", hex(sp), "--json", "--max-insns", "400000000"], capture_output=True, text=True)
        report = json.loads(out.stdout)
        assert report["end"]["reason"] == "exit", report["end"]
        raw = bytes.fromhex(report["console"]["hex"])
        runs.append([int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw), 4)])
    return runs


@pytest.fixture(scope="module")
def host(tmp_path_factory):
    seen = {}

    def values(name: str) -> list[int]:
        if name not in seen:
            tmp = tmp_path_factory.mktemp(name)
            (tmp / "shim.c").write_text(HOST_SHIM)
            subprocess.run([HOST_CC, "-std=gnu99", "-O1", "-fwrapv", "-w", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", PROGRAMS,
                            PROGRAMS / f"{name}.c", tmp / "shim.c", "-o", tmp / "p"], check=True)
            out = subprocess.run([tmp / "p"], capture_output=True, text=True, timeout=600, check=True).stdout
            seen[name] = [int(x, 16) for x in re.findall(r"^[0-9a-f]{8}$", out, re.M)]
        return seen[name]
    return values


@pytest.mark.parametrize(("name", "level"), [(n, lv) for n in NAMES if n not in REFUSED for lv in LEVELS if (n, lv) not in NOT_LINKED])
def test_same_values_as_on_this_computer(name, level, tmp_path, host):
    first, second = ours(tmp_path, name, level)
    assert first == second, "the result depends on the alignment of the stack"
    assert first
    if NO_HOST not in (PROGRAMS / f"{name}.c").read_text():
        assert first == host(name)


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_what_the_compiler_cannot_do_is_refused(name, tmp_path):
    r = clang_run.cc(PROGRAMS / f"{name}.c", tmp_path / "p.o", "O1", ["-I", str(PROGRAMS), "-w"])
    assert r.returncode, "this works now: move it to the other test and correct docs/tools/compiler.md"
