"""Tests of aeon-cc and `emu run program.elf`: C programs are compiled, linked and run, with no firmware file.

They need the compiler (AEON_LLVM_BIN or toolchain-work/llvm-build/bin) and the emulator (EMU_BIN or a build under
emulator-rs/target*/), and are skipped without them.
"""

import os
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROGRAMS = HERE / "programs"
CC = HERE.parent / "aeon-cc"
HELLO = ROOT / "examples/hello/hello.c"
LLVM = Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin")


def _emulator() -> Path | None:
    if os.environ.get("EMU_BIN"):
        return Path(os.environ["EMU_BIN"])
    built = sorted(ROOT.glob("emulator-rs/target*/*/emu"), key=lambda p: p.stat().st_mtime, reverse=True)
    return built[0] if built else None


EMU = _emulator()
needs_tools = pytest.mark.skipif(not (LLVM / "clang").is_file() or EMU is None, reason="compiler or emulator absent")


def cc(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CC), *map(str, args)], capture_output=True, text=True)


def emu_run(program: Path, *options) -> subprocess.CompletedProcess:
    return subprocess.run([str(EMU), "run", str(program), *options], capture_output=True)


def build_and_run(source: Path, tmp_path: Path, *options, run=()) -> subprocess.CompletedProcess:
    program = tmp_path / "program.elf"
    built = cc(*options, source, "-o", program)
    assert built.returncode == 0 and built.stderr == "", built.stderr
    return emu_run(program, *run)


@needs_tools
def test_hello_prints_exactly_its_text(tmp_path):
    r = build_and_run(HELLO, tmp_path, "--board", "aeon-r2-generic", "-Os")
    assert (r.returncode, r.stdout) == (0, b"Hello from AEON, 42\n")
    assert r.stderr == b"emu: board aeon-r2-generic (exists only in the emulator, not a monitor)\n"


@needs_tools
@pytest.mark.parametrize("level", ["-O0", "-Os", "-O2"])
def test_a_main_without_a_return_statement_ends_with_0(tmp_path, level):
    r = build_and_run(PROGRAMS / "no_return.c", tmp_path, level)
    assert (r.returncode, r.stdout) == (0, b"1 1234567\n")
    r = build_and_run(PROGRAMS / "no_return.c", tmp_path, level, "-ffreestanding", "-Wno-return-type")
    assert r.stdout == b"0 1234567\n"  # the user's choice wins


@needs_tools
@pytest.mark.parametrize("level", ["-O0", "-Os", "-O2"])
def test_unsigned_to_float_rounds_to_nearest_even(tmp_path, level):
    values = [0x80000080, 0x80000081, 0x80000180, 0xe21ce681, 0xffffff7f, 0xffffff80, 0xffffffff, 0x7fffffff,
              0x01000001, 0x01000003, 1, 0]
    expected = "".join(f"{struct.unpack('<I', struct.pack('<f', v))[0]:08x}\n" for v in values)
    r = build_and_run(PROGRAMS / "unsigned_to_float.c", tmp_path, level)
    assert (r.returncode, r.stdout.decode()) == (0, expected)


def _align_line(d: int) -> str:
    def many(*a):
        return sum((i + 1) * v for i, v in enumerate(a))

    s = sum(many(1, 2, 3, 4, 5, 6, 7, 9, d) + k * 3 + d + 1 for k in range(3)) + 9 + 1 + 2
    v = 0
    for x in (1, 2, 3, 4, 5, 6, 7, d):
        v = v * 3 + x
    return f"{6 + d} {s} {v} 18 57 {d + 45 * d} {d}\n"


@needs_tools
@pytest.mark.parametrize("level", ["-O0", "-O1", "-Os", "-O2", "-O3"])
def test_locals_get_the_alignment_they_ask_for(tmp_path, level):
    r = build_and_run(PROGRAMS / "align.c", tmp_path, level)
    assert r.stdout.decode() == "".join(_align_line(d) for d in range(17, -1, -1))
    assert r.returncode == 0


PRINTF = b"""\
-42 7 4000000000 beef|A|text|%
31
-2147483648 2147483647 ffffffff
-9223372036854775808 18446744073709551615 123456789abcdef
5 -5 5
[  -42][-0042][12345][000ab][    ab][  z]
[][(null)]
1 2 3 4 5 six
puts
!
"""

RUNTIME = b"""\
data 1234 bss 0
1000000007 21 -3000009021000063
3 300
onetwo 6 -1 0
-abcd-xy
610 42
"""


@needs_tools
@pytest.mark.parametrize("level", ["-O0", "-O1", "-O2", "-O3", "-Os", "-Oz"])
@pytest.mark.parametrize("name, text, code", [("printf", PRINTF, 0), ("runtime", RUNTIME, 7)])
def test_library(name, text, code, level, tmp_path):
    r = build_and_run(PROGRAMS / f"{name}.c", tmp_path, "-Wall", "-Wextra", level)
    assert (r.stdout, r.returncode) == (text, code), r.stderr


@needs_tools
@pytest.mark.parametrize("name, options, text, code, message", [
    ("exit3", [], b"", 3, b""),
    ("endless", ["--limit", "100000"], b"before", 124, b"stopped after 100000 instructions"),
    ("bad_store", [], b"before", 125, b"unknown register 0xa0123400"),
    ("divide", [], b"", 125, b"the program failed at pc"),
])
def test_exit_status(name, options, text, code, message, tmp_path):
    r = build_and_run(PROGRAMS / f"{name}.c", tmp_path, run=options)
    assert (r.stdout, r.returncode) == (text, code), r.stderr
    assert message in r.stderr


@needs_tools
def test_several_files_and_options(tmp_path):
    (tmp_path / "a.c").write_text("extern int two(void); int main(void) { return two() + ONE; }\n")
    (tmp_path / "b.S").write_text(".globl two\n.section .text.two,\"ax\",@progbits\ntwo:\n bt.movi r3,2\n bt.jr r9\n")
    program = tmp_path / "ab.elf"
    built = cc("-D", "ONE=1", tmp_path / "a.c", tmp_path / "b.S", "-o", program)
    assert built.returncode == 0, built.stderr
    assert emu_run(program).returncode == 3


@needs_tools
def test_the_program_names_its_board_and_another_one_is_refused(tmp_path):
    program = tmp_path / "hello.elf"
    assert cc(HELLO, "-o", program).returncode == 0
    data = program.read_bytes()
    assert data.startswith(b"\x7fELF") and b"AEON\0\0\0\0aeon-r2-generic\0emulator only\0" in data
    r = emu_run(program, "--board", "bare-aeon")
    assert r.returncode == 125 and r.stdout == b"" and b"built for board aeon-r2-generic, not bare-aeon" in r.stderr


@needs_tools
def test_a_program_that_is_too_large_does_not_link(tmp_path):
    (tmp_path / "big.c").write_text("static volatile char room[0x600000]; int main(void) { return room[5]; }\n")
    r = cc(tmp_path / "big.c", "-o", tmp_path / "big.elf")
    assert r.returncode == 1 and "will not fit in region 'program'" in r.stderr


@needs_tools
def test_no_library_object_has_a_firmware_name(tmp_path):
    """The library must not carry function names of a maker's firmware, which are in CamelCase."""
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("aeon_cc", str(CC))
    aeon_cc = importlib.util.module_from_spec(importlib.util.spec_from_loader("aeon_cc", loader))
    loader.exec_module(aeon_cc)
    board = aeon_cc.freestanding.OUT / aeon_cc.DEFAULT_BOARD
    for source, options in aeon_cc.RUNTIME:
        obj = tmp_path / "o.o"
        subprocess.run([str(LLVM / "clang"), f"@{board / 'flags'}", *options, "-Wno-unused-command-line-argument", "-isystem",
                        str(HERE.parent / "include"), "-isystem", str(board), "-c", str(source), "-o", str(obj)], check=True)
        names = subprocess.run([str(LLVM / "llvm-nm"), "-j", "--defined-only", str(obj)], capture_output=True, text=True).stdout.split()
        assert names and not [n for n in names if re.search("[a-z][A-Z]", n)], source


@pytest.mark.parametrize("args, message", [
    (["--board", "dell-s718ql", "x.c"], "no memory map for programs without firmware"),
    (["--board", "lg-27gl850", "x.c"], "no memory map for programs without firmware"),
    (["--board", "ktc-m27p20p", "x.c"], "no memory map for programs without firmware"),
    (["--board", "nothing", "x.c"], "unknown board nothing"),
    (["x.c", "-o", "x.bin"], "never a flash image"),
    (["-c", "x.c"], "always compiles and links"),
    (["-maeon-board=dell-up2718q", "x.c"], "chooses the target from --board"),
    (["-mllvm", "-aeon-board=dell-up2718q", "x.c"], "sets this itself"),
    (["x.rs"], "expected a file ending in"),
    ([], "no input file"),
])
def test_refusals_are_one_plain_line(args, message):
    r = cc(*args)
    assert r.returncode == 1 and r.stdout == ""
    assert r.stderr.startswith("aeon-cc: error: ") and message in r.stderr and r.stderr.count("\n") == 1
