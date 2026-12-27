#!/usr/bin/env python3
"""Add the C source line to addresses of patch or module code in emulator reports, traces and crash output.

    poetry run python -I compiler/patchkit/srclines.py OUT/cave.elf [MORE.elf ...] < report.txt
    poetry run python -I compiler/patchkit/srclines.py OUT/cave.elf --addr 0x375012

The ELF files are those patch.py (cave.elf) and link.py (module.elf) leave, built with `-gline-tables-only`. After each `0x...`
address inside one of their functions comes ` <function file.c:LINE>`; assembly stubs have no line and get the function name alone.
Other text passes unchanged. Decimal addresses (the JSON reports) are not rewritten: give them to --addr.
"""
from __future__ import annotations

import argparse
import bisect
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BINS = (ROOT / ".mstarfw/patchkit/bin", Path(os.environ.get("AEON_LLVM_BIN") or ROOT / "toolchain-work/llvm-build/bin"))
ADDRESS = re.compile(r"\b0x[0-9a-fA-F]+\b")
SOURCE = re.compile(r"^; (.+):(\d+)$")
FUNCTION = re.compile(r"^[0-9a-f]+ <.+>:$")
INSTRUCTION = re.compile(r"^\s*([0-9a-f]+):\s")
SYMBOL = re.compile(r"^([0-9a-f]+) ([0-9a-f]+) [Tt] (\S+)$", re.M)


def line_table(objdump: str) -> list[tuple[int, str | None]]:
    """(address, "file:line" or None) of every instruction of `llvm-objdump -d -l` output, by address."""
    out, where = [], None
    for line in objdump.splitlines():
        if FUNCTION.match(line):
            where = None               # a function without line info must not take the previous one's
        elif m := SOURCE.match(line):
            where = f"{m[1].removeprefix(f'{ROOT}/')}:{m[2]}" if m[2] != "0" else where
        elif m := INSTRUCTION.match(line):
            out.append((int(m[1], 16), where))
    return sorted(out, key=lambda e: e[0])


class Lines:
    def __init__(self) -> None:
        self.functions: list[tuple[int, int, str, list]] = []      # (start, end, name, line table of this image)

    def add(self, objdump: str, nm: str) -> None:
        table = line_table(objdump)
        for m in SYMBOL.finditer(nm):
            start, size = int(m[1], 16), int(m[2], 16)
            if size:
                self.functions.append((start, start + size, m[3], table))

    def add_elf(self, elf: Path, bins: Path | None = None) -> None:
        bins = bins or next((b for b in BINS if (b / "llvm-objdump").is_file()), BINS[0])
        def run(*args) -> str:
            r = subprocess.run([str(bins / args[0]), *args[1:], str(elf)], capture_output=True, text=True, timeout=300)
            if r.returncode:
                raise RuntimeError(f"{args[0]} failed: {r.stderr.strip()[-500:]}")
            return r.stdout
        self.add(run("llvm-objdump", "-d", "-l", "--no-show-raw-insn"), run("llvm-nm", "--print-size", "--defined-only"))

    def lookup(self, addr: int) -> str | None:
        """"function file:line" (or the function alone) for an address inside a known function."""
        for start, end, name, table in self.functions:
            if start <= addr < end:
                i = bisect.bisect_right(table, addr, key=lambda e: e[0]) - 1
                where = table[i][1] if i >= 0 and table[i][0] >= start else None
                return f"{name} {where}" if where else name
        return None

    def annotate(self, text: str) -> str:
        def one(m: re.Match) -> str:
            found = self.lookup(int(m[0], 16))
            return f"{m[0]} <{found}>" if found else m[0]
        return ADDRESS.sub(one, text)

    def annotate_values(self, value):
        """The same for every string inside a report made of dicts and lists."""
        if isinstance(value, str):
            return self.annotate(value)
        if isinstance(value, list):
            return [self.annotate_values(v) for v in value]
        if isinstance(value, dict):
            return {k: self.annotate_values(v) for k, v in value.items()}
        return value


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("elf", nargs="+", type=Path)
    p.add_argument("--addr", action="append", type=lambda x: int(x, 0), help="print the line of this address (repeatable)")
    a = p.parse_args(argv)
    lines = Lines()
    try:
        for elf in a.elf:
            lines.add_elf(elf)
    except (OSError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.addr:
        for addr in a.addr:
            print(f"{addr:#x} {lines.lookup(addr) or '?'}")
    else:
        for line in sys.stdin:
            sys.stdout.write(lines.annotate(line))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
