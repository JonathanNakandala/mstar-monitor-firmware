"""Makes the menu simulator's animation from the made-up monitor of the tests. Run from the repository root:

    PYTHONPATH=simulators:mstarfw/src poetry run python -m osd_sim.animate [--out FILE]

No firmware file is read. The menu, its words and its colours are made up (`tests/made_up.py`); the letters are Pillow's
built-in font. So nothing in the picture is from a maker. The buttons and the drawing are the simulator's own code.
"""

import argparse
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mstarfw.codecs.resources import FONT_TAG, Font

from . import view
from .menu import Menu
from .resources import Resources
from .tests import made_up

OUT = Path(__file__).resolve().parents[2] / "docs/tools/images/menu-simulator-moving.gif"
BUTTONS = "ok ok ok up up up back down ok down down ok back back".split()
WIDTH, TOP = 900, 62
PAPER = (38, 38, 38)


def font() -> Font:
    """Letters 16 x 32 with 4 levels each, drawn from Pillow's built-in font."""
    first, last = 32, 126
    letters = ImageFont.load_default(21)
    glyphs, boxes = [], []
    for code in range(first, last + 1):
        cell = Image.new("L", (16, 32))
        ImageDraw.Draw(cell).text((0, 2), chr(code), font=letters, fill=255)
        advance = min(16, max(6, round(letters.getlength(chr(code))) + 1))
        rows = (sum(round(cell.getpixel((x, y)) / 85) << 30 - 2 * x for x in range(16)) for y in range(32))
        glyphs.append(b"".join(row.to_bytes(4, "big") for row in rows))
        boxes.append(bytes((0, advance, 0, 32)))
    n, data = len(glyphs), b"".join(glyphs)
    blocks = struct.pack("<HHH", first, last, 0)
    head = struct.pack("<13I", FONT_TAG, 2, n, 16, 32, 1, 0, 0x80, 0x80 + 4 * n, 1, 128, 0x80 + 4 * n + 6, len(data))
    return Font.parse(head.ljust(0x80, b"\0") + b"".join(boxes) + blocks + data)


def monitor() -> Menu:
    image = made_up.Image()
    image._parts.update(dict.fromkeys((0x110, 0x111, 0x112, 0x120, 0x121, 0x122), font().serialise()))
    made_up.WORDS[1] = "Made-up menu"
    image._parts[0x820] = made_up.strings().serialise()
    return Menu(Resources(image))


def frame(menu: Menu, said: str) -> Image.Image:
    shown = view.picture(menu)
    height = round(shown.h * WIDTH / shown.w)
    sheet = Image.new("RGB", (WIDTH, TOP + height + 30), PAPER)
    drawn = Image.frombytes("RGBA", (shown.w, shown.h), bytes(shown.buf)).resize((WIDTH, height), Image.Resampling.BOX)
    sheet.paste(drawn, (0, TOP), drawn)
    draw = ImageDraw.Draw(sheet)
    draw.text((12, 8), said, fill=(255, 200, 80), font=ImageFont.load_default(26))
    note = "A made-up menu, not a monitor's. Drawn by the menu simulator's code."
    draw.text((12, TOP + height + 6), note, fill=(200, 200, 200), font=ImageFont.load_default(16))
    return sheet


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m osd_sim.animate", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT, help="file to write (default: in docs/tools/images/)")
    args = parser.parse_args(argv)
    saved, view.FIXED = view.FIXED, {}  # the texts that name the real monitor
    try:
        menu = monitor()
        frames = [frame(menu, "Menu closed")]
        for number, button in enumerate(BUTTONS, 1):
            menu.press(button)
            frames.append(frame(menu, f"Press {number} of {len(BUTTONS)}:  {button}"))
    finally:
        view.FIXED = saved
    frames = [f.quantize(48, dither=Image.Dither.NONE) for f in frames]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(args.out, save_all=True, append_images=frames[1:], duration=800, loop=0, optimize=True)
    print(f"{args.out.name}: {WIDTH} x {frames[0].height}, {len(frames)} pictures, {args.out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
