"""From measurements to the four picture stages.

Assumed order of the stages (inferred from how the factory's Color Space presets load them):
    code -> de-gamma (linear light) -> 3x3 -> gamma -> final LUT -> panel

"encoded" mode: gamma = sRGB OETF, the final LUT is indexed by sRGB-encoded panel amount.
"linear" mode (what Dell's program does, plus a pass-through gamma): the final LUT is indexed by linear
panel amount.
"""

from dataclasses import dataclass

import numpy as np

from . import encode as enc
from .targets import Target, srgb_eotf, srgb_oetf, xy_of

LEVELS = (0, 4, 8, 12, 16, 20, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192,
          208, 224, 240, 255)
MODES = ("encoded", "linear")

X256 = np.arange(256) / 255
X1024 = np.minimum(np.arange(1024) / enc.FINAL_ONE, 1)  # final LUT input of each entry


@dataclass
class Settings:
    """Stage contents as floats in 0..1 (matrix: output = matrix @ input)."""

    degamma: np.ndarray  # (3, 256) per input code
    matrix: np.ndarray  # (3, 3)
    gamma: np.ndarray  # (3, 256)
    final: np.ndarray  # (3, 1024)

    def codes(self) -> dict[str, np.ndarray]:
        return {"degamma": enc.to_codes(enc.expand_degamma(self.degamma), enc.PRE),
                "gamma": enc.to_codes(self.gamma, enc.GAMMA),
                "final": enc.to_codes(self.final, enc.POST)}


def identity() -> Settings:
    return Settings(np.tile(X256, (3, 1)), np.eye(3), np.tile(X256, (3, 1)),
                    np.tile(X1024, (3, 1)))


def characterisation_patches() -> np.ndarray:
    """Black, then R, G, B and grey ramps, as code values in 0..1."""
    patches = [(0, 0, 0)]
    for mask in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)):
        patches += [tuple(level * m for m in mask) for level in LEVELS[1:]]
    return np.array(patches, dtype=float) / 255


def neutral_patches() -> np.ndarray:
    return np.repeat(np.array(LEVELS, dtype=float)[:, None] / 255, 3, axis=1)


def _isotonic(y: np.ndarray) -> np.ndarray:
    """Least-squares non-decreasing fit (pool adjacent violators)."""
    blocks: list[list[float]] = []
    for value in y:
        blocks.append([float(value), 1])
        while len(blocks) > 1 and blocks[-2][0] >= blocks[-1][0]:
            v2, n2 = blocks.pop()
            v1, n1 = blocks.pop()
            blocks.append([(v1 * n1 + v2 * n2) / (n1 + n2), n1 + n2])
    return np.concatenate([np.full(int(n), v) for v, n in blocks])


def _pchip(x: np.ndarray, y: np.ndarray, xi: np.ndarray) -> np.ndarray:
    """Shape-preserving cubic interpolation of a non-decreasing curve."""
    h = np.diff(x)
    d = np.diff(y) / h
    m = np.zeros_like(y)
    w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
    ok = d[:-1] * d[1:] > 0
    m[1:-1][ok] = (w1[ok] + w2[ok]) / (w1[ok] / d[:-1][ok] + w2[ok] / d[1:][ok])
    m[0], m[-1] = d[0], d[-1]
    i = np.clip(np.searchsorted(x, xi, side="right") - 1, 0, len(h) - 1)
    t = (xi - x[i]) / h[i]
    return ((2 * t**3 - 3 * t**2 + 1) * y[i] + (t**3 - 2 * t**2 + t) * h[i] * m[i]
            + (-2 * t**3 + 3 * t**2) * y[i + 1] + (t**3 - t**2) * h[i] * m[i + 1])


@dataclass
class PanelModel:
    black: np.ndarray  # XYZ
    primaries: np.ndarray  # columns: XYZ above black of each channel at full drive
    drive: np.ndarray  # sample drive values
    response: np.ndarray  # (3, n): fraction of full-drive light, non-decreasing, 0..1
    additivity_error: float  # relative error of white against black + R + G + B

    def amounts(self, xyz) -> np.ndarray:
        """XYZ (N, 3) to linear channel amounts."""
        return np.linalg.solve(self.primaries, (np.atleast_2d(xyz) - self.black).T).T

    def inverse(self, channel: int, amount: np.ndarray) -> np.ndarray:
        """Drive that gives `amount`, by inverting a finely interpolated response."""
        fine_d = np.linspace(0, 1, 16384)
        fine_f = _pchip(self.drive, self.response[channel], fine_d)
        fine_f = np.maximum.accumulate(fine_f)
        keep = np.concatenate([[True], np.diff(fine_f) > 0])
        return np.interp(amount, fine_f[keep], fine_d[keep])


def fit_panel(patches: np.ndarray, xyz: np.ndarray) -> PanelModel:
    patches, xyz = np.asarray(patches, dtype=float), np.asarray(xyz, dtype=float)
    if len(patches) != len(xyz) or not np.all(np.isfinite(xyz)):
        raise ValueError("bad measurements")
    black = xyz[np.all(patches == 0, axis=1)].mean(axis=0)
    columns, responses, drive = [], [], None
    for c in range(3):
        others = [i for i in range(3) if i != c]
        sel = np.all(patches[:, others] == 0, axis=1) & (patches[:, c] > 0)
        order = np.argsort(patches[sel, c])
        d = patches[sel, c][order]
        light = xyz[sel][order] - black
        if len(d) < 8 or not np.isclose(d[-1], 1):
            raise ValueError("each primary ramp needs at least 8 levels up to full drive")
        full = light[-1]
        if full[1] <= 0.5:
            raise ValueError("a primary produced no light: is the meter on the patch?")
        fraction = light @ full / (full @ full)
        response = _isotonic(np.concatenate([[0.0], fraction]))
        columns.append(full)
        responses.append(np.clip(response / response[-1], 0, 1))
        drive = np.concatenate([[0.0], d])
    primaries = np.array(columns).T
    white_sel = np.all(patches == 1, axis=1)
    error = 0.0
    if white_sel.any():
        white = xyz[white_sel].mean(axis=0)
        error = float(np.linalg.norm(black + primaries.sum(axis=1) - white) / np.linalg.norm(white))
    return PanelModel(black, primaries, drive, np.array(responses), error)


@dataclass
class Solution:
    settings: Settings
    mode: str
    luminance: float  # reached white, cd/m2
    notes: list[str]


def _domain(mode: str, amount):
    return srgb_oetf(amount) if mode == "encoded" else amount


def solve(panel: PanelModel, target: Target, mode: str = "encoded") -> Solution:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode}")
    notes = []
    luminance = target.luminance

    def matrix_for(y):
        return np.linalg.solve(panel.primaries, target.additive(panel.black, y))

    # White must not clip: largest channel amount for white at most 1.
    matrix = matrix_for(luminance)
    if matrix.sum(axis=1).max() > 1:
        low, high = panel.black[1] * 2, luminance
        for _ in range(60):
            mid = (low + high) / 2
            low, high = (mid, high) if matrix_for(mid).sum(axis=1).max() <= 1 else (low, mid)
        luminance, matrix = low, matrix_for(low)
        notes.append(f"luminance limited to {low:.1f} cd/m2 (asked {target.luminance:.1f}); "
                     "raise brightness for more")
    negative = matrix.min()
    if negative < -0.002:
        notes.append(f"target colours reach outside the panel (matrix down to {negative:.3f}); "
                     "they are clipped")
    xy = [xy_of(panel.primaries[:, c]) for c in range(3)]
    notes.append("native primaries " + " ".join(f"({x:.4f},{y:.4f})" for x, y in xy))
    if panel.additivity_error > 0.02:
        notes.append(f"channels are not additive ({panel.additivity_error:.1%}); "
                     "expect larger colour errors")

    degamma = np.tile(target.eotf(X256), (3, 1))
    gamma = np.tile(srgb_oetf(X256) if mode == "encoded" else X256, (3, 1))
    amount = srgb_eotf(X1024) if mode == "encoded" else X1024
    final = np.array([panel.inverse(c, amount) for c in range(3)])
    final = np.maximum.accumulate(np.clip(final, 0, 1), axis=1)
    final[:, 0] = 0
    return Solution(Settings(degamma, matrix, gamma, final), mode, luminance, notes)


def refine(solution: Solution, panel: PanelModel, target: Target, patches, xyz,
           damping: float = 0.7) -> Solution:
    """Correct the final LUT from a grey ramp measured through the current settings."""
    patches, xyz = np.asarray(patches, dtype=float), np.asarray(xyz, dtype=float)
    wanted = panel.amounts(target.xyz(patches, panel.black, solution.luminance))
    got = panel.amounts(xyz)
    final = solution.settings.final.copy()
    order = np.argsort(patches[:, 0])
    for c in range(3):
        u = np.clip(_domain(solution.mode, np.clip(wanted[order, c], 0, 1)), 0, 1)
        # Drive change that would give the wanted amount, by the fitted response's slope.
        here = panel.inverse(c, np.clip(got[order, c], 0, 1))
        there = panel.inverse(c, np.clip(wanted[order, c], 0, 1))
        delta = damping * (there - here)
        delta[patches[order, 0] == 0] = 0
        # Very dark readings are mostly noise: trust them less.
        delta *= np.clip(xyz[order, 1] / (panel.black[1] + 0.5), 0, 1)
        keep = np.concatenate([[True], np.diff(u) > 1e-6])
        corrected = final[c] + np.interp(X1024, u[keep], delta[keep])
        corrected[0] = 0
        final[c] = _isotonic(np.clip(corrected, 0, 1))
    s = solution.settings
    return Solution(Settings(s.degamma, s.matrix, s.gamma, final), solution.mode,
                    solution.luminance, solution.notes)
