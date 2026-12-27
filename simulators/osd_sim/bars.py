"""Level bars. The program draws these itself; how was read in its code.

  across (kind 8)    11 pixels high: a track over the whole window, then a fill of width x value / 100
  up (kind 10)       11 pixels wide, filled from the bottom
  signal (kind 24)   8 pixels high, on one message page; its scale ends at 240

The value is a percentage of the setting's own range. A fill has one colour with the focus and one without. The colours are not in the
colour table but in small records of their own.
"""

from __future__ import annotations

import struct

from . import canvas
from .paint import BAR_ACROSS, BAR_SIGNAL, BARS
from .tables import APP_BASE

# Records of the colours: name -> address. The first two numbers of a record are its two colours, equal in the stock file.
COLOURS = {
    "across track": 0x3FE2E8, "across idle": 0x36AFBC, "across focused": 0x36AFD4, "across locked": 0x36AFA4,
    "up track": 0x3FE330, "up idle": 0x36B01C, "up focused": 0x36B034,
    "signal track": 0x3FE300, "signal": 0x36AFEC,
}
THICKNESS, SIGNAL_THICKNESS, SIGNAL_FULL = 11, 8, 240
# Lowest and highest value of a setting, by the window that takes its buttons. Not listed: 0 to 100.
RANGES = {0x196: (0, 10), 0x218: (0, 5), 0x21B: (5, 60), 0x291: (0, 5), 0x313: (0, 5),
          0x3CF: (0, 219), 0x3D3: (0, 219), 0x3D7: (0, 219)}
BRIGHTNESS, CONTRAST = (0x7F, 0x35E), (0x83, 0x362, 0x1E0)  # in the menu, in the shortcut box; the second PIP/PBP window
LEAST_CONTRAST = 25  # the bar still begins at 0
TRANSPARENCY, TIMER = 0x218, 0x21B
COLOUR_BOXES = 0x3C6  # gain, offset, hue and saturation: numbers without a percent sign
# Settings of a monitor after a factory reset; for others the model takes the middle.
FACTORY = {**dict.fromkeys((*BRIGHTNESS, *CONTRAST), 75), TRANSPARENCY: 1, TIMER: 20}


def limits(window: int) -> tuple[int, int]:
    return RANGES.get(window, (0, 100))


def changed(window: int, value: int, step: int) -> int:
    low, high = limits(window)
    return max(LEAST_CONTRAST if window in CONTRAST else low, min(high, value + step))


def start_value(window: int) -> int:
    return FACTORY.get(window, sum(limits(window)) // 2)


def shown(window: int, value: int) -> str:
    """The number beside a bar."""
    if window == TIMER:
        return f"{value} s"
    return f"{percent(window, value)}" + ("" if window >= COLOUR_BOXES else "%")


def percent(window: int, value: int) -> int:
    low, high = limits(window)
    value = max(low, min(high, value))
    return ((value - low) * 100 + (high - low) // 2) // (high - low)


def colours(program: bytes) -> dict[str, tuple[int, int, int]]:
    return {name: canvas.rgb(struct.unpack_from("<I", program, at - APP_BASE)[0]) for name, at in COLOURS.items()}


def draw(cv, colour, kind: int, rect, value: int, focused: bool) -> None:
    x, y, w, h = rect
    if kind == BAR_ACROSS:
        cv.fill(x, y, w, THICKNESS, colour["across track"])
        cv.fill(x, y, w * min(value, 100) // 100, THICKNESS, colour["across focused" if focused else "across idle"])
    elif kind == BAR_SIGNAL:
        cv.fill(x, y, w, SIGNAL_THICKNESS, colour["signal track"])
        cv.fill(x, y, w * min(value, SIGNAL_FULL) // SIGNAL_FULL, SIGNAL_THICKNESS, colour["signal"])
    else:
        n = h * min(value, 100) // 100
        cv.fill(x, y, THICKNESS, h, colour["up track"])
        cv.fill(x, y + h - n, THICKNESS, n, colour["up focused" if focused else "up idle"])


def painter(res, windows, tree, scene, value_of):
    """The function `Scene.bars` wants: draws every visible bar. `value_of(window)` gives the percentage."""
    colour = colours(res.tables.program)

    def paint(cv, dx: int, dy: int) -> None:
        lit = scene.lit(tree)
        for i in sorted(scene.visible):
            if windows[i].kind in BARS:
                x, y, w, h = tree.rect(i)
                draw(cv, colour, windows[i].kind, (x + dx, y + dy, w, h), value_of(i), i in lit)

    return paint
