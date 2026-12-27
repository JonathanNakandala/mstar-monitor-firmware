"""What the picture should be: primaries, white point, brightness curve and white level."""

from dataclasses import dataclass

import numpy as np
from liveloop.cie import D65, REC2020, xyz_of

PRIMARIES = {
    "display-p3": ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060)),
    "dci-p3": ((0.680, 0.320), (0.265, 0.690), (0.150, 0.060)),
    "srgb": ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060)),
    "rec709": ((0.640, 0.330), (0.300, 0.600), (0.150, 0.060)),
    "adobe-rgb": ((0.640, 0.330), (0.210, 0.710), (0.150, 0.060)),
    "rec2020": REC2020,
}
WHITES = {"dci-p3": (0.314, 0.351)}  # all others: D65
CURVES = {"display-p3": "srgb", "srgb": "srgb", "rec709": "2.4", "adobe-rgb": "2.2", "rec2020": "2.4", "dci-p3": "2.6"}


def xy_of(xyz) -> tuple[float, float]:
    total = float(np.sum(xyz))
    return float(xyz[0]) / total, float(xyz[1]) / total


def srgb_eotf(v):
    v = np.asarray(v, dtype=float)
    return np.where(v <= 0.04045, v / 12.92, ((np.maximum(v, 0) + 0.055) / 1.055) ** 2.4)


def srgb_oetf(v):
    v = np.asarray(v, dtype=float)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 0) ** (1 / 2.4) - 0.055)


@dataclass(frozen=True)
class Target:
    primaries: tuple
    white: tuple
    curve: str  # "srgb" or a power, such as "2.2"
    luminance: float  # cd/m2

    @classmethod
    def named(cls, name: str, luminance: float = 120.0, white=None, curve=None, primaries=None):
        return cls(primaries or PRIMARIES[name], white or WHITES.get(name, D65), curve or CURVES[name], luminance)

    def eotf(self, v):
        if self.curve == "srgb":
            return srgb_eotf(v)
        return np.asarray(v, dtype=float) ** float(self.curve)

    def xyz(self, rgb, black, luminance: float | None = None) -> np.ndarray:
        """Wanted XYZ for code values (N, 3) in 0..1 on a panel with black level `black`."""
        y = self.luminance if luminance is None else luminance
        linear = self.eotf(np.atleast_2d(rgb))
        return black + linear @ self.additive(black, y).T

    def additive(self, black, luminance: float) -> np.ndarray:
        """Linear target RGB to XYZ above black; (1,1,1) gives exactly the white point."""
        white = xyz_of(self.white, luminance)
        columns = np.array([xyz_of(p) for p in self.primaries]).T
        return columns * np.linalg.solve(columns, white - black)
