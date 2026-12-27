"""Reference curves and matrix interpretation of found tables."""

from __future__ import annotations

import math

from .model import Table
from .reference import KR_KB, YCC_PRIMARIES, hlg_oetf, nearest_matrix, pq_eotf, primaries_info, srgb_eotf, srgb_oetf


def reference_values(t: Table) -> list[float] | None:
    """The ideal curve for `t` sampled at its inputs, or None if no standard applies."""
    ref = t.reference
    xs = t.inputs()
    if ref is None or len(t.shape) != 1:
        return None
    if ref == "pq_eotf":
        return [pq_eotf(x) for x in xs]
    if ref == "tone_hlg":
        return [hlg_oetf(i / 512) for i in range(len(xs))]  # the unscaled BT.2100 OETF; the table is it times 1023/1024
    if ref in ("tone_log100", "tone_log316"):
        k = 2.0 if ref == "tone_log100" else 2.5
        return [max(0.0, (math.log10(i / 512) + k) / k) if i > 0 else 0.0 for i in range(len(xs))]  # unscaled; the table is it times 1023/1024 at i/512/a
    kind, _, arg = ref.partition(":")
    if kind == "gamma":
        if arg == "srgb":
            return [srgb_oetf(x) for x in xs]
        try:
            g = float(arg)
        except ValueError:
            return None
        return [x ** (1 / g) for x in xs]
    if kind == "degamma":
        if arg == "srgb":
            return [srgb_eotf(x) for x in xs]
        try:
            g = float(arg)
        except ValueError:
            return None
        return [x**g for x in xs]
    return None


def max_deviation(t: Table) -> float | None:
    r = reference_values(t)
    if r is None:
        return None
    return max(abs(a - b) for a, b in zip(t.values, r))


def interpret(t: Table) -> dict:
    """Matrix and primaries interpretation of `t` (nearest standard, deviation, white point); {} otherwise."""
    ref = t.reference or ""
    if t.dtype in ("f32",) and t.shape == (4, 2):
        return primaries_info(list(t.values))
    if len(t.shape) == 2 and t.shape == (3, 3):
        name, dev = nearest_matrix(list(t.values))
        out = {"nearest_standard": name, "max_deviation": dev}
        for std in KR_KB:
            if name.startswith(std):
                out["primaries_and_white"] = YCC_PRIMARIES[std]
        if ref == "matrix:identity":
            out["max_deviation_from_identity"] = max(abs(a - b) for a, b in zip(t.values, [1, 0, 0, 0, 1, 0, 0, 0, 1]))
        return out
    return {}
