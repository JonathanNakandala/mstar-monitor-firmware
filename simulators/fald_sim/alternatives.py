"""Backlight extraction methods that the firmware does not have.

Each factory returns `extract(frame) -> zone map` (0..0xFF00, linear in LED light), to be used
with `Dimmer(extract=...)` and an identity output curve, so that the firmware's temporal filter,
power limit and driver quantisation still apply.
"""

import numpy as np

from .algorithm import ZONE_H, ZONE_W, ZONES_X, ZONES_Y, spatial_rings
from .metrics import CELLS_X, CELLS_Y, pq
from .optics import PITCH, Optics, weights


def _zones(level: np.ndarray) -> np.ndarray:
    return np.rint(np.clip(level, 0, 1) * 0xFF00).astype(np.int64)


def error_correction(gain: float = 0.5):
    """Average plus a correction from (max - average), after Cho and Kwon 2009. The formula
    avg + gain * (d + d*d/255) is as commonly quoted; the paper itself was not read."""

    def extract(frame):
        d = (frame.max - frame.avg).astype(np.float64)
        code = frame.avg + gain * (d + d * d / 255)
        return _zones((np.clip(code, 0, 255) / 255) ** 2.2)

    return extract


def square_weighted(threshold: float = 0.0625, drop: int = 81):
    """Chen et al., ASID 2006: level from the histogram weighted by grey level squared, then a
    3x3 "no lower than neighbour minus T" filter. Needs statistics the monitor does not gather."""

    def extract(frame):
        level = np.minimum(1.0, threshold * frame.mean_square / 63)  # their 0..63 scale
        return spatial_rings(_zones(level), (drop, 255, 255, 255, 255))

    return extract


def _matrices(optics: Optics):
    parts = []
    for share, sigma in ((1 - optics.tail_weight, optics.sigma),
                         (optics.tail_weight, optics.tail_sigma)):
        if share:
            parts.append((share,
                          weights(ZONES_Y * CELLS_Y, ZONES_Y, ZONE_H, sigma * PITCH),
                          weights(ZONES_X * CELLS_X, ZONES_X, ZONE_W, sigma * PITCH)))
    return parts


def _light(parts, d):
    return sum(s * (wy @ d @ wx.T) for s, wy, wx in parts)


def covering(optics: Optics, iterations: int = 4):
    """PSF-aware greedy covering (the family of Albrecht et al.'s sorted sector covering, much
    simplified): raise each zone by the worst shortfall among its own samples until every sample
    has the light its brightest pixel needs. `optics` is the model the monitor would hold."""
    parts = _matrices(optics)
    own = sum(s * wy[CELLS_Y // 2 :: CELLS_Y].diagonal().mean() *
              wx[CELLS_X // 2 :: CELLS_X].diagonal().mean() for s, wy, wx in parts)

    def extract(frame):
        need = (frame.cells[0].astype(np.float32) / 255) ** 2.2
        d = np.zeros((ZONES_Y, ZONES_X), np.float32)
        for _ in range(iterations):
            short = np.maximum(need - _light(parts, d), 0)
            worst = short.reshape(ZONES_Y, CELLS_Y, ZONES_X, CELLS_X).max(axis=(1, 3))
            d = np.minimum(d + worst / max(own * 2, 1e-3), 1)
        return _zones(d)

    return extract


def optimise(optics: Optics, iterations: int = 60, leak_weight: float = 1.0):
    """Offline bound: projected gradient descent on the backlight, assuming ideal pixel
    compensation, so that shown = clamp(target, light/contrast, light). The error is measured in
    PQ for the brightest and darkest pixel of each sample cell. Not meant to run on the monitor."""
    parts = _matrices(optics)
    peak, leak = optics.peak, 1 / optics.contrast

    def extract(frame):
        hi, lo = ((c.astype(np.float32) / 255) ** 2.2 for c in frame.cells)
        d = np.maximum(hi.reshape(ZONES_Y, CELLS_Y, ZONES_X, CELLS_X).max(axis=(1, 3)), 0)
        pq_hi, pq_lo = pq(peak * hi), pq(peak * lo)
        step, best = 0.05, d
        velocity = np.zeros_like(d)
        for _ in range(iterations):
            b = _light(parts, d)
            eps = 1e-3 * b + 1e-6
            clip = pq(peak * np.minimum(b, hi)) - pq_hi  # <= 0
            glow = pq(peak * np.maximum(b * leak, lo)) - pq_lo  # >= 0
            d_clip = (pq(peak * np.minimum(b + eps, hi)) - pq_hi - clip) / eps
            d_glow = (pq(peak * np.maximum((b + eps) * leak, lo)) - pq_lo - glow) / eps
            g_b = clip * d_clip + leak_weight * glow * d_glow
            g = sum(s * (wy.T @ g_b @ wx) for s, wy, wx in parts)
            velocity = 0.8 * velocity + g / (np.abs(g).max() + 1e-9)
            d = np.clip(d - step * 0.2 * velocity, 0, 1)
            step *= 0.95 if step > 0.005 else 1
            best = d
        return _zones(best)

    return extract
