"""docs/examples/hello.md: its programs, commands, outputs and error messages. Needs the compiler, and the emulator to run them.

`AEON_LLVM_BIN` and `EMU_BIN` say where these are, if not in the usual place.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TOOLS = Path(os.environ.get("AEON_LLVM_BIN") or REPO / "toolchain-work/llvm-build/bin")
EMU = Path(os.environ.get("EMU_BIN") or REPO / "emulator-rs/target/release/emu")
PAGE = (REPO / "docs/examples/hello.md").read_text(encoding="utf-8")
README = (REPO / "examples/hello/README.md").read_text(encoding="utf-8")
HELLO = REPO / "examples/hello/hello.c"

compiler = pytest.mark.skipif(not all((TOOLS / name).is_file() for name in ("clang", "ld.lld", "llvm-objdump")),
                              reason="needs the AEON compiler")
emulator = pytest.mark.skipif(not EMU.is_file(), reason="needs the emulator")


def blocks(kind):
    return re.findall(rf"```{kind}\n(.*?)```", PAGE, re.S)


def aeon_cc(*args, tools=TOOLS):
    return subprocess.run([sys.executable, REPO / "compiler/cc/aeon-cc", *args], capture_output=True, text=True,
                          env={**os.environ, "AEON_LLVM_BIN": str(tools)})


def run(source, folder, *options):
    """Compile and run. Gives what a terminal shows, and the exit status."""
    program = folder / "program.elf"
    built = aeon_cc("-Os", source, "-o", program)
    assert (built.returncode, built.stdout + built.stderr) == (0, "")
    ran = subprocess.run([EMU, "run", *options, program], capture_output=True, text=True)
    return ran.stderr + ran.stdout, ran.returncode


def own(folder, text):
    path = folder / "own.c"
    path.write_text(text)
    return path


def test_the_page_shows_the_program_of_the_example():
    assert blocks("c")[0] == HELLO.read_text()


@compiler
@emulator
def test_hello(tmp_path):
    said, status = run(HELLO, tmp_path)
    assert status == 0
    assert said == blocks("text")[0] and said in README


@compiler
@emulator
def test_the_changed_program(tmp_path):
    said, status = run(own(tmp_path, blocks("c")[1]), tmp_path)
    assert f"{said}{status}\n" == blocks("text")[1]
    assert run(own(tmp_path, "int main(void) { return 300; }"), tmp_path)[1] == 44 and "`return 300;` gives 44" in PAGE


@compiler
def test_the_listing_is_what_the_compiler_makes(tmp_path):
    program = tmp_path / "hello.elf"
    assert aeon_cc("-Os", HELLO, "-o", program).returncode == 0
    said = subprocess.run([TOOLS / "llvm-objdump", "-d", "--disassemble-symbols=main", program],
                          capture_output=True, text=True, check=True).stdout
    assert blocks("text")[2] in said
    text = program.read_bytes()
    assert b"\0Hello from AEON" in text  # the page says that r3 is the address of the text
    sections = subprocess.run([TOOLS / "llvm-objdump", "-s", "-j", ".rodata", program],
                              capture_output=True, text=True, check=True).stdout
    assert re.search(r"201530 0048656c", sections), "the text is not at 0x201531"


def test_a_missing_compiler(tmp_path):
    said = aeon_cc(HELLO, "-o", tmp_path / "x.elf", tools=tmp_path).stderr
    assert said.strip().replace(str(tmp_path), ".../toolchain-work/llvm-build/bin") in PAGE


@compiler
def test_the_messages_of_the_compiler(tmp_path):
    said = aeon_cc(HELLO, "-o", tmp_path / "out/hello.elf").stderr
    assert said.strip().replace(f"{tmp_path}/", "") in PAGE
    said = aeon_cc(own(tmp_path, "int main(void) { return nope(); }"), "-o", tmp_path / "x.elf").stderr
    assert "error: call to undeclared function 'nope'" in said and "error: call to undeclared function 'nope'" in PAGE
    said = subprocess.run([TOOLS / "clang", "--target=aeon-unknown-elf", "-maeon-board=dell-up2718q", "-c", HELLO, "-o",
                           tmp_path / "x.o"], capture_output=True, text=True).stderr
    assert "fatal error: 'stdio.h' file not found" in said and "fatal error: 'stdio.h' file not found" in PAGE


@compiler
@emulator
def test_a_program_that_does_not_end(tmp_path):
    said, status = run(own(tmp_path, "int main(void) { for (;;); }"), tmp_path, "--limit", "1000")
    assert status == 124 and "The exit status is 124" in PAGE
    assert "emu: stopped after 1000 instructions (--limit) at pc 0x" in said
    assert "emu: stopped after 600000000 instructions (--limit) at pc 0x" in PAGE
    options = subprocess.run([EMU, "run", "--help"], capture_output=True, text=True).stdout
    assert re.search(r"--limit.*?\[default: 600000000\]", options, re.S)
