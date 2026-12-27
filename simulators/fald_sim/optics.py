"""The physical side. Every number in `Optics` is an assumption; none was measured here."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .algorithm import PWM_FULL, SCREEN_H, SCREEN_W, ZONE_H, ZONE_W, led_byte
from .layout import Layout

SCALE = 5  # simulation pixel = 5x5 panel pixels
W, H = SCREEN_W // SCALE, SCREEN_H // SCALE
PITCH = (ZONE_W * ZONE_H) ** 0.5  # panel pixels


@dataclass(frozen=True)
class Optics:
    sigma: float = 0.6  # core Gaussian of one zone's light spread, in zone pitches
    tail_weight: float = 0.15  # share of the light in a wide second Gaussian
    tail_sigma: float = 1.5  # zone pitches
    contrast: float = 1000.0  # LCD native contrast ratio, on axis
    gamma: float = 2.2  # LCD code to transmission
    peak: float = 1200.0  # cd/m2, white with every zone at duty 1600
    ambient: float = 0.0  # cd/m2 reflected by the screen

    def transmission(self, code) -> np.ndarray:
        leak = 1.0 / self.contrast
        return leak + (1 - leak) * (np.asarray(code, np.float32) / 255.0) ** self.gamma


def _erf(x: np.ndarray) -> np.ndarray:
    # Abramowitz and Stegun 7.1.26, error below 2e-7; avoids a scipy dependency.
    t = 1 / (1 + 0.3275911 * np.abs(x))
    poly = t * (
        0.254829592
        + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429)))
    )
    return np.sign(x) * (1 - poly * np.exp(-x * x))


@lru_cache(maxsize=None)
def weights(samples: int, zones: int, zone_px: int, sigma_px: float) -> np.ndarray:
    """(samples, zones): share of light at evenly spaced points from each zone along one axis,
    with the cavity walls as mirrors. Rows sum to 1, so a uniform map gives uniform light."""
    return edge_weights(samples, tuple(range(0, (zones + 1) * zone_px, zone_px)), sigma_px)


@lru_cache(maxsize=None)
def edge_weights(samples: int, edges: tuple, sigma_px: float) -> np.ndarray:
    """`weights` for zones between the given borders (panel pixels, from 0), which need not be equal."""
    bounds = np.array(edges)
    size, left, width = bounds[-1], bounds[:-1], np.diff(bounds)
    x = (np.arange(samples) + 0.5) * size / samples
    out = np.zeros((samples, len(width)))
    s = sigma_px * 2**0.5
    for lo in (left, -left - width, 2 * size - left - width):
        out += 0.5 * (_erf((x[:, None] - lo) / s) - _erf((x[:, None] - lo - width) / s))
    return (out / out.sum(axis=1, keepdims=True)).astype(np.float32)


def spread(level: np.ndarray, optics: Optics, width: int, height: int) -> np.ndarray:
    """Relative light on a width x height grid from a (rows, columns) map of relative LED output. The zone grid is
    the map's shape, and the sigmas are in that grid's zone pitches, so the spread scales with the zone size."""
    layout = Layout(level.shape[1], level.shape[0])
    out = np.zeros((height, width), np.float32)
    for share, sigma in ((1 - optics.tail_weight, optics.sigma),
                         (optics.tail_weight, optics.tail_sigma)):
        if share:
            wx = edge_weights(width, layout.x_edges, sigma * layout.pitch)
            wy = edge_weights(height, layout.y_edges, sigma * layout.pitch)
            out += share * (wy @ level.astype(np.float32) @ wx.T)
    return out


def relative_level(duty: np.ndarray) -> np.ndarray:
    """LED output 0..1 as the drivers see it (duty >> 4, assumed linear in light)."""
    return (led_byte(duty) * 16).astype(np.float32) / PWM_FULL


def backlight(duty: np.ndarray, optics: Optics) -> np.ndarray:
    """Relative backlight (1 = every zone at 1600) on the simulation grid."""
    return spread(relative_level(duty), optics, W, H)


def shrink(a: np.ndarray) -> np.ndarray:
    """Mean over SCALE x SCALE panel pixels."""
    return a.reshape(H, SCALE, W, SCALE).mean(axis=(1, 3), dtype=np.float32)


def grow(a: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(a, SCALE, 0), SCALE, 1)


def compensate(code: np.ndarray, estimate: np.ndarray, gamma: float = 2.2,
               max_gain: float = np.inf) -> tuple:
    """Raise panel codes to make up for backlight below full: code * (1/estimate)^(1/gamma).

    `estimate` is the assumed relative backlight on the simulation grid. Returns the new frame
    and the fraction of non-black pixels that would need more than 5 % over 255. This is the full inverse that the unused
    table in the image encodes; how the hardware would interpolate zone levels is unknown.
    """
    gain = np.minimum(np.maximum(estimate, 1 / 1024) ** (-1 / gamma), max_gain)
    gain = grow(gain).astype(np.float32)
    wanted = code * gain
    lit = code > 0
    clipped = float((wanted[lit] > 255 * 1.05).mean()) if lit.any() else 0.0
    return np.clip(np.rint(wanted), 0, 255).astype(np.uint8), clipped
