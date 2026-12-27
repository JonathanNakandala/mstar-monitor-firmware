"""Assemble and link the loader's and the manager's assembly for fixed addresses, with this project's own assembler and linker."""

import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "mstarfw/src"), str(ROOT / "compiler/patchkit")]

import patch  # noqa: E402

WORK = ROOT / ".mstarfw/loader"  # git ignores it


def sections(elf: bytes) -> dict[str, bytes]:
    """The sections of a 32-bit little-endian ELF file that hold bytes, by name without the leading dot."""
    if elf[:6] != b"\x7fELF\x01\x01":
        raise ValueError("not a 32-bit little-endian ELF file")
    (table,) = struct.unpack_from("<I", elf, 0x20)
    size, count, names = struct.unpack_from("<HHH", elf, 0x2E)
    heads = [struct.unpack_from("<6I", elf, table + i * size) for i in range(count)]
    strings = heads[names][4]
    found = {}
    for name, kind, _flags, _address, offset, length in heads:
        if kind == 1 and length:  # SHT_PROGBITS
            start = strings + name
            found[elf[start : elf.index(b"\0", start)].decode().removeprefix(".")] = elf[offset : offset + length]
    return found


def check_order(source: str) -> None:
    """Every `.equ` stands before the first use of its name. The assembler once took a word offset whose name was only
    defined further down as four times too large, and said nothing. This also protects a build with an older one."""
    seen = set()
    for number, line in enumerate(source.splitlines(), 1):
        code = line.split("#")[0]
        if m := re.match(r"\s*\.(?:equ|set)\s+(\w+)", code):
            if m[1] in seen:
                raise patch.PatchError(f"line {number}: {m[1]} is used before it is defined")
        seen.update(re.findall(r"[A-Za-z_]\w*", code))


def assemble(name: str, source: str) -> Path:
    check_order(source)
    WORK.mkdir(parents=True, exist_ok=True)
    text, obj = WORK / f"{name}.s", WORK / f"{name}.o"
    text.write_text(source)
    patch.run([patch.tool("llvm-mc"), "-triple=aeon-unknown-elf", f"-aeon-board={patch.BOARD}", "-filetype=obj", text, "-o", obj])
    patch.check_branches(obj, text)
    return obj


def sizes(name: str, source: str) -> dict[str, int]:
    """Bytes of each section. They do not depend on where the sections go."""
    return {section: len(data) for section, data in sections(assemble(name, source).read_bytes()).items()}


def build(name: str, source: str, where: dict[str, int], symbols: dict[str, int]) -> dict[str, bytes]:
    """The bytes of each section of `where` (name: address), with `symbols` as the addresses outside."""
    obj, elf, script = assemble(name, source), WORK / f"{name}.elf", WORK / f"{name}.ld"
    script.write_text("\n".join([*(f"{k} = {v:#x};" for k, v in symbols.items()), "SECTIONS {",
                                 *(f"  .{n} {at:#x} : SUBALIGN(1) {{ *(.{n}) }}" for n, at in sorted(where.items(), key=lambda i: i[1])),
                                 "  /DISCARD/ : { *(.data) *(.bss) }", "}", ""]))
    patch.run([patch.tool("lld"), "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-e", "0", "-T", script, "-o", elf, obj])
    found = sections(elf.read_bytes())
    return {section: found[section] for section in where}


def halves(name: str, value: int) -> list[str]:
    """A 32-bit constant as the two that `bg.movhi` and `bg.ori` take."""
    return [f".equ {name}_HI, {value >> 16:#x}", f".equ {name}_LO, {value & 0xFFFF:#x}"]
