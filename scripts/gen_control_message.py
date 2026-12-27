#!/usr/bin/env python3
"""Draw a question for the brightness and its answer, byte by byte, for the page about control codes.

    python scripts/gen_control_message.py            # draw it
    python scripts/gen_control_message.py --check    # say whether the committed picture is up to date

The question is built and the answer is checked by the flash tool's own code (`fwtool/model.py`), so a wrong byte stops this
script. Nothing here opens a device or sends anything.
"""

from __future__ import annotations

import argparse
import sys
from functools import reduce
from operator import xor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "calibration"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from fwtool import model  # noqa: E402
from tables.svg import INK, SOFT, Svg  # noqa: E402

SVG = ROOT / "docs" / "control-codes" / "images" / "brightness-message.svg"
WRITE = model.CHANNEL << 1  # the monitor's address and a last bit: 0 the computer sends, 1 it reads
READ = WRITE | 1
START_OF_ANSWER = 0x50  # counted in the checksum of an answer although it is not sent
CODE = 0x10  # brightness
HIGHEST, NOW = 100, 75  # the example

FRAME, VALUE, CHECK = "#ececec", "#dbe7f5", "#f9cf66"  # what a byte is for
MONO = 'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"'


def question() -> bytes:
    """Every byte the computer sends to ask for a setting."""
    return bytes([WRITE]) + model._frame(bytes([0x01, CODE]))


def answer() -> bytes:
    """Every byte of the monitor's answer, after the address with which the computer starts to read."""
    body = bytes([0x02, 0x00, CODE, 0x00]) + HIGHEST.to_bytes(2, "big") + NOW.to_bytes(2, "big")
    head = bytes([WRITE, 0x80 | len(body)]) + body
    return head + bytes([reduce(xor, head, START_OF_ANSWER)])


def checked(asked: bytes, answered: bytes) -> tuple[int, int, int]:
    """Code, highest value and value now, as the project's own reader sees the answer."""
    if reduce(xor, asked) != 0:
        raise ValueError("the checksum of the question is wrong")
    body = model._parse(answered)
    if body is None or len(body) != 8 or body[:2] != b"\x02\x00" or body[2] != asked[4]:
        raise ValueError("the project's own code does not accept this answer")
    return body[2], int.from_bytes(body[4:6], "big"), int.from_bytes(body[6:8], "big")


def mono(s: Svg, x: float, y: float, words: str, size: float) -> None:
    s.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{INK}" text-anchor="middle" {MONO}>{words}</text>')


def row(s: Svg, y: float, parts) -> None:
    """Boxes for (bytes, kind, two or three lines of label); a part of two bytes is one wide box."""
    x, one = 20.0, 78
    for data, fill, words in parts:
        w = one * len(data)
        s.rect(x + 1, y, w - 2, 44, fill, "#767676")
        for n, b in enumerate(data):
            mono(s, x + one * (n + 0.5), y + 29, f"{b:02X}", 20)
        for n, line in enumerate(words):
            s.text(x + w / 2, y + 63 + n * 17, line, size=13, anchor="middle", fill=INK if n == 0 else SOFT)
        x += w


def sum_line(s: Svg, y: float, data: bytes, first: str) -> None:
    s.parts.append(f'<text x="20" y="{y}" font-size="15" fill="{INK}" {MONO}>'
                   f'{first}{" ^ ".join(f"{b:02X}" for b in data[:-1])} = <tspan font-weight="700">{data[-1]:02X}</tspan></text>')


def picture() -> str:
    asked, answered = question(), answer()
    code, highest, now = checked(asked, answered)
    s = Svg(900, 560, f"Asking for the brightness, code {code:02X}, and the answer {now} of {highest}, byte by byte")
    s.text(20, 30, "Asking for the brightness, byte by byte", size=19, weight="600")
    s.text(20, 52, f"An example, not a recording: the monitor answers {now} of {highest}. All bytes are hexadecimal.", size=14, fill=SOFT)
    for n, (fill, words) in enumerate(((FRAME, "address and length"), (VALUE, "content: what the length counts"), (CHECK, "checksum"))):
        x = (20, 190, 460)[n]
        s.rect(x, 68, 16, 16, fill, "#767676")
        s.text(x + 22, 81, words, size=13)

    s.text(20, 122, "Question: computer to monitor", weight="600")
    row(s, 136, [
        (asked[0:1], FRAME, ("Address", "of the", "monitor")),
        (asked[1:2], FRAME, ("Source", "computer")),
        (asked[2:3], FRAME, ("Length", f"80 + {asked[2] & 0x7F}", "bytes")),
        (asked[3:4], VALUE, ("Command", "read a", "setting")),
        (asked[4:5], VALUE, ("Code", "brightness")),
        (asked[5:6], CHECK, ("Checksum",))])
    sum_line(s, 264, asked, "")

    s.text(20, 318, "Answer: monitor to computer", weight="600")
    s.text(236, 318, f"after a short wait; the computer fetches it with the address {READ:02X}", size=13, fill=SOFT)
    row(s, 332, [
        (answered[0:1], FRAME, ("Source", "monitor")),
        (answered[1:2], FRAME, ("Length", f"80 + {answered[1] & 0x7F}", "bytes")),
        (answered[2:3], VALUE, ("Command", "answer to", "read")),
        (answered[3:4], VALUE, ("Result", "no error")),
        (answered[4:5], VALUE, ("Code", "brightness")),
        (answered[5:6], VALUE, ("Type", "ordinary", "value")),
        (answered[6:8], VALUE, ("Highest value", f"{answered[6]:02X}{answered[7]:02X} = {highest}")),
        (answered[8:10], VALUE, ("Value now", f"{answered[8]:02X}{answered[9]:02X} = {now}")),
        (answered[10:11], CHECK, ("Checksum",))])
    sum_line(s, 460, answered, f"{START_OF_ANSWER:02X} ^ ")

    s.text(20, 502, "^ is XOR, bit by bit: the result has a 1 where the two bits differ. The checksum takes in every byte before it.",
           size=14)
    s.text(20, 524, f"In an answer the sum begins with {START_OF_ANSWER:02X}, a byte that is not sent.", size=14)
    return s.document()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 if the committed picture is out of date")
    args = ap.parse_args(argv)
    svg = picture()
    if args.check:
        if SVG.is_file() and SVG.read_text(encoding="utf-8") == svg:
            return 0
        print(f"out of date: {SVG.relative_to(ROOT)}")
        return 1
    SVG.parent.mkdir(parents=True, exist_ok=True)
    SVG.write_text(svg, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
