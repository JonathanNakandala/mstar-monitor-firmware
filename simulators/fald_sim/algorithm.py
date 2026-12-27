"""The dimming pipeline in the firmware's integer arithmetic.

The addresses beside the stages are those of the functions in the Dell UP2718Q's application, as a disassembler shows
them (add 0x3800 for the address while running). Zone maps are int64 arrays of shape (rows, columns): (16, 24) for the
Dell, other grids through `layout.Layout`. Zone values run 0..0xFF00 ("8.8") until the LED copy, which runs 0..0xFFFF.

Not reproduced: the histogram match that swaps curves (0x23a430), the vendor test patterns, the
thermal fallback (0x27a854), and whatever the statistics hardware does before writing its bytes.
"""

from dataclasses import dataclass

import numpy as np

from .layout import DELL, Layout, reduce_zones

ZONES_X, ZONES_Y = DELL.cols, DELL.rows  # the Dell's grid; other grids pass a `Layout`
ZONES = ZONES_X * ZONES_Y
SCREEN_W, SCREEN_H = 3840, 2160
ZONE_W, ZONE_H = SCREEN_W // ZONES_X, SCREEN_H // ZONES_Y
PWM_FULL = 1600
LEVEL_HDR = 0xFFFF


@dataclass(frozen=True)
class Params:
    """Settings of one run. The defaults are HDR backlight mode with Smart HDR Normal."""

    blend: int = 0  # 2E:3E, 0 = block average .. 8 = block maximum
    input_curve: int | tuple = 0  # table number, or an explicit 256-entry tuple
    output_curve: int | tuple = 2
    weights: tuple = (92, 48, 34, 0, 0)  # 2E:48,B0,B1,84,85
    spatial: str = "blur"  # "blur" (2E:88 bit 6 set), "rings" (clear), "none"
    up: int = 246  # 2E:87
    down: int = 246  # 2E:49
    low_th: int = 20  # 2E:AE
    high_th: int = 54  # 2E:AF
    per_zone: bool = False  # 2E:88 bit 7: thresholds act on each zone, not the frame mean
    max_speed: int = 0  # 2E:52
    strength: int = 255  # 2E:4A, 0 = every zone full
    min_clamp: int = 0  # 2E:86
    global_strength: int = 255  # 2E:4B
    level16: int = LEVEL_HDR  # brightness word
    budget: int = 190080
    flat: bool = False  # LD context +0x11 == 0: every zone takes global_strength, whatever the picture


def brightness_level16(osd: int, knee: int = 74, maximum: int = 128) -> int:
    """SDR brightness to level16 (0x260a7d, 0x27b4e2). Knee and maximum are per-unit EEPROM
    bytes; the defaults are the values the firmware falls back to."""
    if osd <= 75:
        out = 3 + osd * (knee - 3) // 75
    else:
        out = knee + (osd - 75) * (maximum - knee) // 25
    return (out * 18688 - 56002) // 125 + 1792


def block_stats(code: np.ndarray, layout: Layout = DELL) -> tuple:
    """Per-zone (average, maximum) bytes of a 2160x3840 uint8 frame.

    Assumption: the hardware block averages the panel-side code of the brightest channel and
    truncates. The real statistics source and its low-pass (2E:3B) are unknown.
    """
    if code.shape != (SCREEN_H, SCREEN_W):
        raise ValueError(f"frame must be {SCREEN_H}x{SCREEN_W}, got {code.shape}")
    total, peak, pixels = reduce_zones(code, layout)
    return total // pixels, peak


def blend(avg: np.ndarray, peak: np.ndarray, a: int) -> np.ndarray:
    """0x2d9842 with one statistics block per zone."""
    peak16 = peak << 8
    avg16 = np.minimum(avg << 8, peak16)
    return (avg16 * (8 - a) + a * peak16 + 4) >> 3


def apply_curve(zones: np.ndarray, table) -> np.ndarray:
    """0x2d8401: 256-entry byte table, linear interpolation on the low byte."""
    if table is None:
        return zones
    table = np.asarray(table, np.int64)
    msb, lsb = zones >> 8, zones & 0xFF
    low = table[msb] << 8
    high = table[np.minimum(msb + 1, 255)] << 8
    return (high * lsb + low * (256 - lsb)) >> 8


def clamp_weights(weights: tuple) -> list:
    """The weight clamping of the blur style: centre + 2 * the others = 256."""
    w = list(weights)
    left = 256 - w[0]
    for k in range(1, 5):
        w[k] = min(w[k], left >> 1)
        left -= 2 * w[k]
    w[0] += left
    return w


def spatial_blur(zones: np.ndarray, weights: tuple) -> np.ndarray:
    """0x2d8e63, bit 6 set: horizontal then vertical blur, each max()ed with its input."""
    w = clamp_weights(weights)
    taps = max((k for k in range(5) if w[k]), default=0) + 1

    def one_axis(a: np.ndarray, axis: int) -> np.ndarray:
        n = a.shape[axis]
        total = a * w[0]
        for k in range(1, taps):
            for offset in (-k, k):
                total = total + w[k] * a.take(np.clip(np.arange(n) + offset, 0, n - 1), axis)
        return np.maximum(a, (total + 0x80) >> 8)

    return one_axis(one_axis(zones, 1), 0)


def spatial_rings(zones: np.ndarray, drops: tuple) -> np.ndarray:
    """0x2d8e63, bit 6 clear: each zone is at least `neighbour - drop[ring]`; a drop of 255
    disables a ring. Dell's rings are square: ring r is the edge of the (2r+1) x (2r+1) square (compared with the
    stock routine)."""
    out = zones.copy()
    rows, cols = zones.shape
    for dy in range(-5, 6):
        for dx in range(-5, 6):
            ring = max(abs(dx), abs(dy))
            if not 1 <= ring <= 5 or drops[ring - 1] >= 255:
                continue
            moved = np.zeros_like(zones)
            if abs(dy) < rows and abs(dx) < cols:  # else every neighbour is outside
                moved[max(-dy, 0) : rows - max(dy, 0), max(-dx, 0) : cols - max(dx, 0)] = zones[
                    max(dy, 0) : rows - max(-dy, 0), max(dx, 0) : cols - max(-dx, 0)
                ]
            out = np.maximum(out, moved - (drops[ring - 1] << 8))
    return out


class TemporalFilter:
    """0x2d9670 / 0x2d839d."""

    def __init__(self, layout: Layout = DELL):
        self.previous = np.zeros(layout.shape, np.int64)
        self.mean = 0

    def observe(self, zones: np.ndarray) -> int:
        """Change of the frame mean since the previous update."""
        mean = (int(zones.sum()) + zones.size // 2) // zones.size
        diff = abs(mean - self.mean)
        self.mean = mean
        return diff

    def step(self, zones: np.ndarray, p: Params) -> np.ndarray:
        frame_diff = self.observe(zones)
        low, high = p.low_th << 8, p.high_th << 8

        def strength(k: int, diff) -> np.ndarray:
            ramp = k * (high - diff) // max(high - low, 1)
            return np.where(diff >= high, 0, np.where(diff <= low, k, ramp))

        prev = self.previous
        diff = np.abs(zones - prev) if p.per_zone else frame_diff
        alpha = np.where(zones > prev, strength(p.up, diff), strength(p.down, diff))
        out = (alpha * prev + (256 - alpha) * zones + 0x80) >> 8
        out = out + np.where(out == prev, np.sign(zones - out), 0)
        if p.max_speed:
            limit = p.max_speed << 8
            out = np.clip(out, prev - limit, prev + limit)
        self.previous = out
        return out


def apply_strength(zones: np.ndarray, strength: int, min_clamp: int) -> np.ndarray:
    """0x2d9df4."""
    s = strength + 1 if strength > 128 else strength
    out = (s * zones + (256 - s) * 0xFF00 + 128) >> 8
    return np.maximum(out, min_clamp << 8)


def led_copy(zones: np.ndarray, p: Params) -> np.ndarray:
    """0x2d9d6c: 0..0xFF00 to 0..0xFFFF, times the global strength; with `p.flat` one level everywhere."""
    if p.flat:
        return np.full_like(zones, (p.global_strength * 0xFFFF // 0xFF) & 0xFFFF)
    return (zones + (zones >> 8)) * p.global_strength // 255


def led_duty(zones16: np.ndarray, p: Params) -> tuple:
    """0x2395bf: per-zone duty 0..1600 and the status word (1: a zone above 1440 after the
    limit, else 0). Stock stores 2 for a limited frame and then always stores 0 or 1 over it."""
    g = p.level16 // 255
    duty = (g * zones16 // 257) * PWM_FULL // 0xFFFF
    total = int(duty.sum())
    if total > p.budget:
        duty = duty * p.budget // total
    return duty, int(duty.max() > 1440)


def led_byte(duty: np.ndarray) -> np.ndarray:
    """What the driver chips receive (0..100)."""
    return duty >> 4


class Dimmer:
    """One instance per sequence; call `frame` once per output frame.

    `extract(stats_frame) -> zone map` replaces everything before the temporal filter (used for
    algorithms the firmware does not have). It receives the object passed to `frame`.
    """

    def __init__(self, firmware, params: Params = Params(), extract=None, layout: Layout = DELL):
        self.layout = layout
        self.fw = firmware
        self.p = params
        self.extract = extract
        self.temporal = TemporalFilter(layout)

    def _table(self, selector, tables):
        return tables[selector] if isinstance(selector, int) else selector

    def target(self, frame) -> np.ndarray:
        """Zone map before the temporal filter. `frame` has `.avg` and `.max` (rows x columns), or is a
        2160x3840 code array."""
        if self.extract is not None:
            return self.extract(frame)
        avg, peak = block_stats(frame, self.layout) if isinstance(frame, np.ndarray) else (frame.avg, frame.max)
        z = blend(avg, peak, self.p.blend)
        z = apply_curve(z, self._table(self.p.input_curve, self.fw.input_curves))
        if self.p.spatial == "blur":
            return spatial_blur(z, self.p.weights)
        if self.p.spatial == "rings":
            return spatial_rings(z, self.p.weights)
        return z

    def finish(self, z: np.ndarray) -> tuple:
        """Stages after the temporal filter. Returns (duty, status)."""
        p = self.p
        z = apply_strength(z, p.strength, p.min_clamp)
        z = apply_curve(z, self._table(p.output_curve, self.fw.output_curves))
        leds = led_copy(z, p)
        return led_duty(leds, p)

    def frame(self, frame) -> tuple:
        return self.finish(self.temporal.step(self.target(frame), self.p))

    def steady(self, frame) -> tuple:
        """The result for a still picture: the temporal filter converges exactly to its input."""
        return self.finish(self.target(frame))
