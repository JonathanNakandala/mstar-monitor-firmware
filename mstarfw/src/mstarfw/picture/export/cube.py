"""Adobe/Resolve .cube 1D LUT writer and reader (a LUT_1D_SIZE file with one RGB triple per line, domain 0..1)."""

from __future__ import annotations

from ..model import Curve1D


def resample(xs: list[float], ys: list[float], n: int) -> list[float]:
    """Linear resampling of a curve onto n uniform inputs over 0..1 (holds the end values outside the sampled range)."""
    out, j = [], 0
    for k in range(n):
        x = k / (n - 1)
        while j < len(xs) - 2 and xs[j + 1] < x:
            j += 1
        x0, x1 = xs[j], xs[j + 1]
        f = 0.0 if x1 == x0 else min(max((x - x0) / (x1 - x0), 0.0), 1.0)
        out.append(ys[j] + f * (ys[j + 1] - ys[j]))
    return out


def to_cube(t: Curve1D, size: int | None = None) -> str:
    xs, ys = t.xs(), list(t.values)
    uniform = t.inputs is None
    if size is not None or not uniform:
        ys = resample(xs, ys, size or 1024)
    lines = [f'TITLE "{t.id}"', f"# {t.title}", f"# source: picture-viewer; role {t.role}; units {t.units}",
             f"LUT_1D_SIZE {len(ys)}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    lines += [f"{y:.8f} {y:.8f} {y:.8f}" for y in ys]
    return "\n".join(lines) + "\n"


def read_cube_1d(text: str) -> list[float]:
    """The first channel of a 1D .cube file."""
    vals, size = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("LUT_1D_SIZE"):
            size = int(line.split()[1])
        elif line[0] in "-+.0123456789":
            vals.append(float(line.split()[0]))
    if size is None or size != len(vals):
        raise ValueError(f"cube size {size} does not match {len(vals)} entries")
    return vals
