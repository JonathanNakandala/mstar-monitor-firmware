"""Helpers of the tests that run the assembler and disassembler, llvm-mc.

`assemble` returns the bytes and text of every instruction, `build` an object file, `disassemble` the instructions in a string of hex
digits. Flags are llvm-mc's own (`-aeon-allow-unconfirmed=T2`); the reference board is added unless a flag names a board or turns the
instruction policy off.
"""
import json
import re
import subprocess
from pathlib import Path

import aeon_run as ar
import elfutil
import pytest

MC = ar.tool("llvm-mc")
BOARD = ar.BOARD
FORMS = ar.FORMS
needs_mc = pytest.mark.skipif(MC is None, reason="the compiler is not built (compiler/llvm_build.py)")
NO_POLICY = "-aeon-no-policy"
ENCODING = re.compile(r"^\s*(.*?)\s*# encoding: \[(.*?)\]\s*$")
DIAGNOSTIC = re.compile(r"^[^:\n]*:(\d+):\d+: (error|warning): (.*)$")


def run(args: list[str], text: str) -> subprocess.CompletedProcess:
    return subprocess.run([MC, "-triple=aeon-unknown-elf", *args], input=text, capture_output=True, text=True, timeout=600)


def with_board(flags: tuple[str, ...]) -> list[str]:
    names = {f.split("=")[0] for f in flags}
    return list(flags) if names & {"-aeon-board", NO_POLICY, "-aeon-gates-only"} else [f"-aeon-board={BOARD}", *flags]


def byte(token: str) -> int:
    """One byte of `# encoding: [..]`: 0x64, 0x64'A' or 0b000000AA. Letters stand for bits a relocation fills in; they read as zero."""
    token = token.strip()
    return int(re.sub("[A-Za-z]", "0", token[2:]), 2) if token.startswith("0b") else int(token.split("'")[0], 16)


def instructions(output: str) -> list[tuple[str, str]]:
    """[(hex, text)] of an output made with -show-encoding."""
    found = (ENCODING.match(line) for line in output.splitlines())
    return [("".join(f"{byte(b):02x}" for b in m.group(2).split(",")), re.sub(r"[ \t]+", " ", m.group(1)).strip()) for m in found if m]


def errors(stderr: str) -> list[tuple[int, str]]:
    """[(line, message)] of the errors."""
    found = (DIAGNOSTIC.match(line) for line in stderr.splitlines())
    return [(int(m.group(1)), m.group(3)) for m in found if m and m.group(2) == "error"]


def assemble(text: str, *flags: str) -> tuple[list[tuple[str, str]], str]:
    """([(hex, text)], error text). Nothing is returned when any line is refused."""
    r = run(["-filetype=asm", "-show-encoding", *with_board(flags)], text)
    return (instructions(r.stdout) if r.returncode == 0 else []), r.stderr.strip()


def one(line: str, *flags: str) -> str:
    """The hex digits of one instruction, '' when it is refused."""
    out, _ = assemble(line + "\n", *flags)
    return out[0][0] if out else ""


def build(tmp: Path, source: str, *flags: str) -> elfutil.Elf | None:
    """The object file, None when the source is refused."""
    obj = tmp / "t.o"
    obj.unlink(missing_ok=True)
    r = run(["-filetype=obj", *with_board(flags), "-o", str(obj)], source + "\n")
    return elfutil.Elf(obj.read_bytes()) if r.returncode == 0 else None


def text_of(tmp: Path, source: str, *flags: str) -> bytes:
    elf = build(tmp, source, *flags)
    assert elf is not None, source
    return elf.section(".text").data


def disassemble(hexs: str) -> list[tuple[str, str]]:
    """[(hex of the input, text)]; a byte where no instruction starts is `.byte N`."""
    raw = bytes.fromhex(hexs)
    r = run(["--disassemble", "-show-encoding"], "\n".join(f"0x{b:02x}" for b in raw))  # one byte per line: a warning's line is the byte
    warned = (DIAGNOSTIC.match(line) for line in r.stderr.splitlines())
    bad = {int(m.group(1)) - 1 for m in warned if m and "invalid instruction encoding" in m.group(3)}
    good, out, at = iter(instructions(r.stdout)), [], 0
    while at < len(raw):
        if at in bad:
            out.append((f"{raw[at]:02x}", f".byte {raw[at]}"))
            at += 1
        else:
            text_hex, text = next(good)
            n = len(text_hex) // 2
            out.append((raw[at:at + n].hex(), text))
            at += n
    return out


def forms() -> list[dict]:
    return json.loads(FORMS.read_text())["forms"]
