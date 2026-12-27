"""srclines.py: addresses of our code get their C line. The parsing runs on made-up text; the rest needs the built clang."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("patchkit_srclines", Path(__file__).parents[1] / "srclines.py")
srclines = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srclines)

DUMP = f"""\
00376000 <stub>:
  376000:      	bg.j	0x376010

00376010 <f>:
; f():
; {srclines.ROOT}/a/dim.c:12
  376010:      	bt.addi	r3,0x1
  376012:      	bt.jr	r9
"""
NM = "00376000 00000004 T stub\n00376010 00000004 t f\n00376014 00000004 D data\n"


def made_up():
    lines = srclines.Lines()
    lines.add(DUMP, NM)
    return lines


def test_lookup():
    lines = made_up()
    assert lines.lookup(0x376012) == "f a/dim.c:12"
    assert lines.lookup(0x376000) == "stub"          # no line: it must not take f's or a neighbour's
    assert lines.lookup(0x376014) is None            # data
    assert lines.lookup(0x2DD042) is None            # stock code


def test_annotate_leaves_other_text():
    lines = made_up()
    assert lines.annotate("fault at pc 0x00376012, r9 0x2dd042") == "fault at pc 0x00376012 <f a/dim.c:12>, r9 0x2dd042"
    assert lines.annotate_values({"a": ["0x376010"], "n": 0x376010}) == {"a": ["0x376010 <f a/dim.c:12>"], "n": 0x376010}


BINS = srclines.BINS[1]
EMU = Path(os.environ.get("EMU_BIN") or srclines.ROOT / "emulator-rs/target/release/emu")
FLAGS = ["-target", "aeon-unknown-elf", "-maeon-board=dell-up2718q", "-ffreestanding", "-fno-unwind-tables",
         "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-Os"]
SOURCE = """\
__attribute__((noinline)) int f(volatile int *p, int a) {
    a += 3;
    *p = a;                        /* line 3: the store that faults */
    return a;
}
__attribute__((section(".text.entry"))) int start(void) {
    return f((volatile int *)0x40000000, 1);
}
"""


def built_clang() -> Path:
    if not all((BINS / n).is_file() for n in ("clang-23", "lld", "llvm-mc", "llvm-objdump", "llvm-nm")):
        pytest.skip("our clang is not built")
    return BINS


def run(bins: Path, *args) -> str:
    return subprocess.run([bins / args[0], *map(str, args[1:])], capture_output=True, text=True, check=True).stdout


def build(bins: Path, tmp: Path, stem: str, *extra: str) -> tuple[Path, bytes]:
    (tmp / "t.c").write_text(SOURCE)
    (tmp / "l.ld").write_text("SECTIONS { .text 0x534000 : SUBALIGN(1) { *(.text.entry) *(.text .text.*) } }\n")
    run(bins, "clang-23", *FLAGS, *extra, "-c", tmp / "t.c", "-o", tmp / f"{stem}.o")
    link = ["lld", "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-e", "start", "-T", tmp / "l.ld", tmp / f"{stem}.o"]
    run(bins, *link, "-o", tmp / f"{stem}.elf")
    run(bins, *link, "--oformat=binary", "-o", tmp / f"{stem}.bin")
    return tmp / f"{stem}.elf", (tmp / f"{stem}.bin").read_bytes()


def test_compiled_code_has_lines_and_the_same_bytes(tmp_path):
    bins = built_clang()
    elf, code = build(bins, tmp_path, "g", "-gline-tables-only")
    assert code == build(bins, tmp_path, "n")[1]
    lines = srclines.Lines()
    lines.add_elf(elf, bins)
    found = {lines.lookup(a) for a in range(0x534000, 0x534000 + len(code))} - {None}
    assert any(f.startswith("f ") and f.endswith("t.c:3") for f in found), \
        f"{found}"


def test_a_crash_shows_its_line(tmp_path):
    bins = built_clang()
    if not EMU.is_file():
        pytest.skip("the release emu is not built")
    elf, _ = build(bins, tmp_path, "g", "-gline-tables-only")
    r = subprocess.run([EMU, "bare", elf], capture_output=True, text=True, timeout=60)
    assert r.returncode == 1, r.stdout + r.stderr                  # 1: fault
    lines = srclines.Lines()
    lines.add_elf(elf, bins)
    assert "t.c:3>" in lines.annotate(r.stdout), r.stdout


def test_label_differences_are_written(tmp_path):
    """The assembler works out a difference of two labels itself; DWARF unit lengths depend on it."""
    bins = built_clang()
    (tmp_path / "d.s").write_text("\t.section .d,\"a\"\n\t.long b-a\n\t.short b-a\na:\n\t.zero 0x1234\nb:\n")
    run(bins, "llvm-mc", "-triple=aeon-unknown-elf", "-aeon-board=dell-up2718q", "-filetype=obj", tmp_path / "d.s", "-o", tmp_path / "d.o")
    assert "34120000 3412" in run(bins, "llvm-objdump", "-s", "-j", ".d", tmp_path / "d.o")
