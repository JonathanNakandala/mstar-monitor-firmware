"""SMPTE ST 2084 (PQ) and patch geometry. Pure functions, no hardware."""

M1 = 2610 / 16384
M2 = 2523 / 4096 * 128
C1 = 3424 / 4096
C2 = 2413 / 4096 * 32
C3 = 2392 / 4096 * 32
PEAK = 10000.0


def pq_to_nits(code: float) -> float:
    """EOTF: signal 0..1 to cd/m2."""
    if not 0 <= code <= 1:
        raise ValueError("PQ code must be within 0..1")
    p = code ** (1 / M2)
    return PEAK * (max(p - C1, 0) / (C2 - C3 * p)) ** (1 / M1)


def nits_to_pq(nits: float) -> float:
    """Inverse EOTF: cd/m2 to signal 0..1."""
    if not 0 <= nits <= PEAK:
        raise ValueError("luminance must be within 0..10000 cd/m2")
    y = (nits / PEAK) ** M1
    return ((C1 + C2 * y) / (1 + C3 * y)) ** M2


def quantise(code: float, bits: int = 10) -> float:
    """The signal value a `bits`-deep surface stores for `code`."""
    top = (1 << bits) - 1
    return round(code * top) / top


def patch_size(percent: float, width: int = 3840, height: int = 2160) -> tuple[int, int]:
    """Centred patch with the screen's aspect ratio covering `percent` of its area."""
    if not 0 < percent <= 100:
        raise ValueError("window percentage must be within (0, 100]")
    scale = (percent / 100) ** 0.5
    return round(width * scale), round(height * scale)
