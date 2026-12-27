"""A very small assembler for made-up AEON programs in tests: a dozen instructions, labels and data. The decoder that reads the
result back is the project's own (`emu-aeon-decode`)."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

DEMO = Path(__file__).parent / "data" / "code_demo.s"
BASE = 0x203800  # what the synthetic image's descriptor gives
R = r"r(\d+)"


def _half(word: int) -> bytes:
    return word.to_bytes(2, "big")


def _long(word: int) -> bytes:
    return word.to_bytes(4, "big")


def _address(rd: int, value: int) -> bytes:
    """`bg.movhi rD,hi` and `bg.ori rD,rD,lo`."""
    return _long(0xC0000001 | rd << 21 | (value >> 16) << 5) + _long(0xC8000000 | rd << 21 | rd << 16 | value & 0xFFFF)


def _operand(text: str, labels: dict[str, int], base: int) -> int:
    if re.fullmatch(r"-?(0x[0-9a-f]+|\d+)", text):
        return int(text, 0)
    return base + labels.get(text, 0)


def _encode(op: str, args: list[str], at: int, labels: dict[str, int], base: int) -> bytes:
    reg = [int(a[1:]) for a in args if re.fullmatch(R, a)]
    last = _operand(args[-1], labels, base) if args and not re.fullmatch(R, args[-1]) else 0
    match op:
        case ".word":
            return b"".join(_operand(a, labels, base).to_bytes(4, "little") for a in args)
        case ".asciz":
            return args[0].encode() + b"\0"
        case "la":
            return _address(reg[0], last)
        case "jal" | "j":
            return _long(0xE4000000 | ((last - base - at) & 0x1FFFFFF) << 1 | (op == "j"))
        case "addi" | "movi":
            return _half((0x9C00 if op == "addi" else 0x9800) | reg[0] << 5 | last & 0x1F)
        case "mov" | "add":
            return _half((0x8800 if op == "mov" else 0x8C00) | reg[0] << 5 | reg[1])
        case "jr":
            return _half(0x8409 | reg[0] << 5)
        case "lwz":  # bn.lwz rD,0(rA)
            return (0x0C0002 | reg[0] << 13 | reg[1] << 8).to_bytes(3, "big")
    raise ValueError(f"unknown instruction {op!r}")


def assemble(source: str, base: int = BASE) -> tuple[bytes, dict[str, int]]:
    """(the program, label -> run-time address)."""
    labels: dict[str, int] = {}
    for _ in range(2):  # the second pass knows every label; no size depends on one
        out = bytearray()
        for line in source.splitlines():
            line = line.split("#")[0].strip()
            if m := re.match(r"(\w+):\s*(.*)", line):
                labels[m[1]], line = len(out), m[2]
            if not line:
                continue
            op, _, rest = line.partition(" ")
            args = shlex.split(rest) if op == ".asciz" else [a.strip() for a in rest.split(",")]
            if op == ".org":
                assert len(out) <= int(args[0], 0), line
                out += bytes(int(args[0], 0) - len(out))
            else:
                out += _encode(op, args, len(out), labels, base)
    return bytes(out), {k: base + v for k, v in labels.items()}


def demo_image(base: int = BASE) -> tuple[bytes, dict[str, int]]:
    """A whole synthetic firmware image that holds the demo program; `base` is where the program thinks it runs."""
    from mstarfw import synthetic
    from mstarfw.image import edit
    from mstarfw.image.model import FirmwareImage

    app, labels = assemble(DEMO.read_text(), base)
    img = FirmwareImage.parse(synthetic.build_image())
    return edit.replace_application(img, app).image.to_bytes(), labels
