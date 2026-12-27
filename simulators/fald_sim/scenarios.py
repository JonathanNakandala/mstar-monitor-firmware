"""Moving test material, reduced to what the scorer needs: per-frame zone statistics and, at a
few probe rectangles of uniform content, the code shown there."""

from dataclasses import dataclass

import numpy as np

from . import patterns
from .algorithm import SCREEN_H, SCREEN_W, ZONE_H, ZONE_W, ZONES_X, ZONES_Y
from .algorithms import SUB_X, SUB_Y
from .optics import SCALE


class Stats:
    def __init__(self, code: np.ndarray):
        h, w = ZONE_H // SUB_Y, ZONE_W // SUB_X
        blocks = code.reshape(ZONES_Y * SUB_Y, h, ZONES_X * SUB_X, w)
        total = blocks.sum(axis=(1, 3), dtype=np.int64)
        self.sub_avg = total // (h * w)
        self.sub_max = blocks.max(axis=(1, 3)).astype(np.int64)

        def zones(a):
            return a.reshape(ZONES_Y, SUB_Y, ZONES_X, SUB_X)

        self.avg = zones(total).sum(axis=(1, 3)) // (ZONE_W * ZONE_H)
        self.max = zones(self.sub_max).max(axis=(1, 3))


@dataclass
class Probe:
    name: str
    box: tuple  # (x0, y0, x1, y1) in panel pixels
    code: float

    @property
    def slices(self):
        x0, y0, x1, y1 = (int(v) for v in self.box)
        return slice(y0 // SCALE, -(-y1 // SCALE)), slice(x0 // SCALE, -(-x1 // SCALE))


@dataclass
class Scene:
    frames: list  # Stats
    probes: list  # per frame, list of Probe
    lead_in: int = 90  # copies of the first frame shown first, not scored


def _scene(codes_and_probes, lead_in: int = 90) -> Scene:
    frames, probes = [], []
    for code, p in codes_and_probes:
        frames.append(Stats(code))
        probes.append(p)
    return Scene(frames, probes, lead_in)


def _around(name, cx, cy, size, code) -> Probe:
    return Probe(name, (cx - size // 2, cy - size // 2, cx + size // 2, cy + size // 2), code)


def step() -> Scene:
    on = patterns.box(patterns.CX, patterns.CY, 200, 200)
    off = patterns.blank()
    spot = [_around("spot", patterns.CX, patterns.CY, 200, 255)]
    a, b = Stats(off), Stats(on)
    return Scene([a] * 3 + [b] * 150 + [a] * 150, [spot] * 303, lead_in=0)


def moving(size: int, speed: int, count: int = 70) -> Scene:
    def make():
        for i in range(count):
            x = 900 + speed * i
            probes = [_around("object", x, patterns.CY, size, 255)]
            if x - 420 >= 900:
                probes.append(_around("trail", x - 420, patterns.CY, size, 0))
            yield patterns.box(x, patterns.CY, size, size), probes

    return _scene(make())


def _field_probes(code, avoid_y=None) -> list:
    """Small rectangles spread over the screen, clear of the highlights."""
    return [_around("field", x, y, 60, code)
            for x in (560, 1360, 2160, 2960) for y in (400, 1080, 1520)]


def grain(level: int, sigma: float, count: int = 48) -> Scene:
    """A static dim scene with a soft highlight, plus new noise every frame."""
    rng = np.random.default_rng(3)
    base = patterns.box(3300, 500, 240, 240, 200, level).astype(np.float32)
    coarse = (SCREEN_H // 3, SCREEN_W // 3)

    def make():
        for _ in range(count):
            noise = rng.normal(0, sigma, coarse).astype(np.float32)
            noise = np.repeat(np.repeat(noise, 3, 0), 3, 1)
            yield np.clip(base + noise, 0, 255).astype(np.uint8), _field_probes(level)

    return _scene(make())


def sparks(count: int = 48) -> Scene:
    """Dark video with isolated bright specks that appear for one frame."""
    rng = np.random.default_rng(4)

    def make():
        for _ in range(count):
            f = patterns.blank(24)
            for x, y in zip(rng.integers(0, SCREEN_W - 6, 40), rng.integers(0, SCREEN_H - 6, 40)):
                f[y : y + 4, x : x + 4] = 230
            yield f, _field_probes(24)

    return _scene(make())


def cut() -> Scene:
    """Bright scene, hard cut to a dark one with a lamp, and back."""
    bright = patterns.box(1200, 700, 1600, 900, 220, 90)
    dark = patterns.box(3000, 1500, 200, 200, 255, 12)
    a, b = Stats(bright), Stats(dark)
    pa = [_around("a", 1200, 700, 200, 220), _around("corner", 3000, 1500, 200, 90)]
    pb = [_around("a", 1200, 700, 200, 12), _around("corner", 3000, 1500, 200, 255)]
    return Scene([a] * 2 + [b] * 90 + [a] * 90, [pa] * 2 + [pb] * 90 + [pa] * 90)


def fade_up(count: int = 90) -> Scene:
    """A scene fading in from black."""

    def make():
        for i in range(count):
            v = min(200, round(200 * i / 60))
            yield patterns.box(1920, 1080, 1280, 720, v), [_around("centre", 1920, 1080, 200, v)]

    return _scene(make())


def subtitles(count: int = 120) -> Scene:
    """Dark video with a slowly drifting brighter shape; a subtitle comes and goes."""
    text = patterns.subtitle() > 0

    def make():
        for i in range(count):
            f = patterns.box(700 + 6 * i, 600, 500, 400, 90, 28)
            on = (i // 30) % 2 == 1
            if on:
                f[text] = 255
            probes = [_around("beside", x, y, 50, 28)
                      for x, y in ((1000, 1870), (1920, 1760), (2860, 1870), (1920, 2080))]
            if on:
                probes.append(Probe("text", (1350, 1840, 2490, 2000), 255))
            yield f, probes

    return _scene(make())


def stars(count: int = 80, speed: int = 3) -> Scene:
    """A star field panning slowly."""
    rng = np.random.default_rng(5)
    xs, ys = rng.integers(0, SCREEN_W - 8, 120), rng.integers(0, SCREEN_H - 8, 120)

    def make():
        for i in range(count):
            f = patterns.blank()
            probes = []
            for n, (x0, y) in enumerate(zip(xs, ys)):
                x = int((x0 + speed * i) % (SCREEN_W - 8))
                f[y : y + 6, x : x + 6] = 255
                if n < 30:
                    probes.append(Probe(f"star{n}", (x, int(y), x + 6, int(y) + 6), 255))
            yield f, probes

    return _scene(make())


def blink() -> Scene:
    """A box blinking at 15 Hz on a static dim field."""
    a, b = (patterns.box(patterns.CX, patterns.CY, 120, 120, v, 40) for v in (255, 40))
    probe = [_around("beside", patterns.CX + 100, patterns.CY, 40, 40)]
    sa, sb = Stats(a), Stats(b)
    # the lead-in ends bright, so the first second is the filter drifting to its mean
    return Scene([sa, sa, sb, sb] * 40, [probe] * 160)


SCENES = {
    "step": step,
    "fast": lambda: moving(120, 16),
    "slow": lambda: moving(120, 3),
    "small": lambda: moving(40, 8),
    "grain": lambda: grain(40, 8.0),
    "dark_grain": lambda: grain(12, 5.0),
    "sparks": sparks,
    "cut": cut,
    "fade_up": fade_up,
    "subtitles": subtitles,
    "stars": stars,
    "blink": blink,
}
