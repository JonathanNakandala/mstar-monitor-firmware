"""Numbers from simulated luminance."""

from functools import cached_property

import numpy as np

from . import patterns
from .algorithm import PWM_FULL, ZONE_H, ZONE_W, ZONES_X, ZONES_Y, block_stats
from .layout import DELL, Layout
from .optics import SCALE, Optics, backlight, compensate, shrink

FPS = 60  # assumed rate of the dimming interrupt
HALO_THRESHOLD = 0.05  # cd/m2 above which a black pixel counts as glowing
CELLS_X, CELLS_Y = 4, 5  # samples per zone given to the PSF-aware extractors


def pq(nits: np.ndarray) -> np.ndarray:
    """SMPTE ST 2084 code value on a 10-bit scale, a roughly perceptually even unit."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    y = np.power(np.clip(nits, 0, 10000) / 10000, m1)
    return 1023 * np.power((c1 + c2 * y) / (1 + c3 * y), m2)


class Frame:
    """A picture and everything derived from it that no dimming setting changes."""

    def __init__(self, code: np.ndarray, layout: Layout = DELL):
        self.code = code
        self.avg, self.max = block_stats(code, layout)
        self._t = {}

    def transmission(self, optics: Optics) -> np.ndarray:
        key = (optics.contrast, optics.gamma)
        if key not in self._t:
            self._t[key] = shrink(optics.transmission(self.code))
        return self._t[key]

    def target(self, optics: Optics) -> np.ndarray:
        """Ideal luminance: the code shown with a backlight that is full everywhere."""
        return optics.peak * shrink((self.code.astype(np.float32) / 255) ** optics.gamma)

    @cached_property
    def cells(self) -> tuple:
        """(max, min) code per sample cell."""
        h, w = ZONE_H // CELLS_Y, ZONE_W // CELLS_X
        blocks = self.code.reshape(ZONES_Y * CELLS_Y, h, ZONES_X * CELLS_X, w)
        return blocks.max(axis=(1, 3)), blocks.min(axis=(1, 3))

    @cached_property
    def mean_square(self) -> np.ndarray:
        blocks = self.code.reshape(ZONES_Y, ZONE_H, ZONES_X, ZONE_W).astype(np.uint32)
        return (blocks * blocks).mean(axis=(1, 3))

    @cached_property
    def black(self) -> np.ndarray:
        return shrink((self.code == 0).astype(np.float32)) == 1

    @cached_property
    def top(self) -> np.ndarray:
        share = shrink((self.code == self.code.max()).astype(np.float32))
        return share == 1 if (share == 1).any() else share > 0

    @cached_property
    def distance(self) -> np.ndarray:
        """Chessboard distance in panel pixels from the nearest non-black sim pixel."""
        grown = ~self.black
        out = np.where(grown, 0, 10**6)
        for d in range(1, 201):
            g = grown.copy()
            g[1:] |= grown[:-1]
            g[:-1] |= grown[1:]
            g[:, 1:] |= g[:, :-1].copy()
            g[:, :-1] |= g[:, 1:].copy()
            out[g & ~grown] = d * SCALE
            grown = g
            if grown.all():
                break
        return np.minimum(out, 201 * SCALE)


def render(frame: Frame, duty: np.ndarray, optics: Optics, comp: Optics | str | None = None,
           max_gain: float = np.inf):
    """Luminance in cd/m2 and the clipped fraction.

    `comp`: None; an `Optics` used to estimate the backlight for pixel compensation (the true one,
    or a wrong one); or "zones", compensation from each block's own zone level, no spread model.
    """
    light = backlight(duty, optics)
    t, clipped = frame.transmission(optics), 0.0
    if comp is not None:
        if isinstance(comp, str):
            estimate = backlight(duty, Optics(sigma=0.05, tail_weight=0.0))
        else:
            estimate = light if comp == optics else backlight(duty, comp)
        code, clipped = compensate(frame.code, estimate, optics.gamma, max_gain)
        t = shrink(optics.transmission(code))
    return optics.peak * light * t + optics.ambient, clipped


def still_metrics(frame: Frame, duty: np.ndarray, optics: Optics, comp=None,
                  original: Frame | None = None, max_gain: float = np.inf) -> dict:
    """`original` is the intended picture when the host has altered `frame`."""
    lum, clipped = render(frame, duty, optics, comp, max_gain)
    ref = original or frame
    target = ref.target(optics)
    out = {
        "highlight_nits": float(lum[ref.top].mean()),
        "power": float(duty.sum() / (duty.size * PWM_FULL)),
        "pq_error": float(np.abs(pq(lum) - pq(target)).mean()),
        "clipped": clipped,
    }
    if ref.black.any():
        halo = lum[ref.black]
        glowing = ref.black & (lum > HALO_THRESHOLD + optics.ambient)
        far = ref.black & (ref.distance >= ref.distance[ref.black].max())
        out["halo_max_nits"] = float(halo.max())
        out["halo_radius_px"] = int(ref.distance[glowing].max()) if glowing.any() else 0
        out["glow_area"] = float(glowing.mean())
        out["black_far_nits"] = float(lum[far].mean())
    return out


def run(dimmer, frames, latency: int = 1):
    """Yield the (duty, status) on the LEDs while each frame is shown: statistics of the frame
    `latency` updates earlier."""
    queue = []
    for f in frames:
        queue.append(dimmer.frame(f))
        yield queue[max(len(queue) - 1 - latency, 0)]


def step_metrics(make_dimmer, optics: Optics, latency: int = 1, frames: int = 150) -> dict:
    """Black, then a 200 px white square, then black again. Times are of the backlight."""
    on = Frame(patterns.box(patterns.CX, patterns.CY, 200, 200))
    off = Frame(patterns.blank())
    seq = [off] * 3 + [on] * frames + [off] * frames
    spot = on.top
    light = np.array([backlight(duty, optics)[spot].mean()
                      for duty, _ in run(make_dimmer(), seq, latency)])
    rise, fall = light[3 : 3 + frames], light[3 + frames :]
    final = rise[-1]

    def first(condition):
        hits = np.flatnonzero(condition)
        return int(hits[0]) if hits.size else frames

    return {
        "rise90_ms": first(rise >= 0.9 * final) * 1000 / FPS,
        "fall10_ms": first(fall <= 0.1 * final) * 1000 / FPS,
    }


def moving_frames(size: int = 120, speed: int = 16, count: int = 60) -> list:
    """A bright square moving right, as (Frame, centre x)."""
    out = []
    for i in range(count):
        x = 1000 + speed * i
        out.append((Frame(patterns.box(x, patterns.CY, size, size)), x))
    return out


def moving_metrics(make_dimmer, optics: Optics, sequence, latency: int = 1, comp=None,
                   size: int = 120, host=None) -> dict:
    """The square against what the same settings give it when it stands still at each of the
    same positions (so zone alignment is not counted as lag)."""
    settle = 90
    shown = [(host(f, make_dimmer) if host else f) for f, _ in sequence]
    frames = [shown[0]] * settle + shown
    y0, y1 = (patterns.CY - size // 2) // SCALE, (patterns.CY + size // 2) // SCALE

    def window(lum, x):
        return lum[y0:y1, -(-(x - size // 2) // SCALE) : (x + size // 2) // SCALE]

    still = []
    for f, (_, x) in zip(shown, sequence):
        lum, _ = render(f, make_dimmer().steady(f)[0], optics, comp)
        still.append(float(window(lum, x).mean()))
    means, trail = [], []
    for i, (duty, _) in enumerate(run(make_dimmer(), frames, latency)):
        if i < settle:
            continue
        frame, x = shown[i - settle], sequence[i - settle][1]
        lum, _ = render(frame, duty, optics, comp)
        means.append(float(window(lum, x).mean()))
        if x - 400 >= sequence[0][1]:  # where the square was some frames ago, black now
            trail.append(float(window(lum, x - 400).mean()))
    m, ref = np.array(means[5:]), np.array(still[5:])
    ratio = m / ref
    return {
        "moving_nits": float(m.mean()),
        "moving_vs_still": float(ratio.mean()),
        "pumping": float((ratio.max() - ratio.min()) / ratio.mean()),
        "still_position_ripple": float((ref.max() - ref.min()) / ref.mean()),
        "max_frame_jump": float(np.abs(np.diff(m)).max() / m.mean()),
        "trail_nits": float(np.mean(trail)) if trail else 0.0,
    }


def flicker_metric(make_dimmer, optics: Optics, latency: int = 1, comp=None, host=None) -> float:
    """A small box blinking between white and dim grey at 15 Hz on a static dim grey field.
    Returns the peak-to-peak swing, relative to the mean, of the static grey just beside it."""
    a, b = (Frame(patterns.box(patterns.CX, patterns.CY, 120, 120, v, 40)) for v in (255, 40))
    if host:
        a, b = host(a, make_dimmer), host(b, make_dimmer)
    frames = [b] * 90 + [a, a, b, b] * 16
    y, x = patterns.CY // SCALE, (patterns.CX + 100) // SCALE  # 100 px right of the centre
    seen = []
    for i, (duty, _) in enumerate(run(make_dimmer(), frames, latency)):
        if i >= 110:
            lum, _ = render(frames[i], duty, optics, comp)
            seen.append(float(lum[y - 4 : y + 4, x - 4 : x + 4].mean()))
    seen = np.array(seen)
    return float((seen.max() - seen.min()) / seen.mean())
