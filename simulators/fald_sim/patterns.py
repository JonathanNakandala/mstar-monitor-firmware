"""Test pictures as 2160x3840 uint8 panel codes (grey). Not the monitor's HDR input signal."""

import numpy as np

from .algorithm import SCREEN_H as H
from .algorithm import SCREEN_W as W

# An off-grid centre, so that small objects sit inside one zone and not on a corner.
CX, CY = 12 * 160 + 80, 8 * 135 + 65


def blank(level: int = 0) -> np.ndarray:
    return np.full((H, W), level, np.uint8)


def box(cx: int, cy: int, w: int, h: int, value: int = 255, back: int = 0) -> np.ndarray:
    f = blank(back)
    f[max(cy - h // 2, 0) : cy + (h + 1) // 2, max(cx - w // 2, 0) : cx + (w + 1) // 2] = value
    return f


def window(percent: float) -> np.ndarray:
    side = (percent / 100) ** 0.5
    return box(W // 2, H // 2, round(W * side), round(H * side))


def subtitle(value: int = 255, back: int = 0) -> np.ndarray:
    """Two lines of blocky glyph strokes near the bottom."""
    f = blank(back)
    rng = np.random.default_rng(1)
    for y, x0, x1 in ((1840, 1100, 2740), (1940, 1350, 2490)):
        for x in range(x0, x1, 40):
            if rng.random() < 0.15:
                continue
            f[y : y + 60, x : x + 10] = value
            top = y + int(rng.integers(0, 50))
            f[top : top + 10, x : x + 30] = value
    return f


def starfield() -> np.ndarray:
    f = blank()
    rng = np.random.default_rng(2)
    for x, y, v in zip(rng.integers(0, W - 4, 300), rng.integers(0, H - 4, 300),
                       rng.integers(120, 256, 300)):
        f[y : y + 4, x : x + 4] = v
    return f


STILLS = {
    "dot20": lambda: box(CX, CY, 20, 20),
    "dot100": lambda: box(CX, CY, 100, 100),
    "window1": lambda: window(1),
    "window10": lambda: window(10),
    "subtitle": subtitle,
    "subtitle_dark": lambda: subtitle(back=40),
    "starfield": starfield,
    "midgrey_spot": lambda: box(CX, CY, 200, 200, 255, 50),
}
