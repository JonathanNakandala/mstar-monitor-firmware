"""Academy/ASC Common LUT Format (CLF, .clf XML, version 3) writer for 1D curves and 3x3 matrices, and a reader for tests."""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

from ..model import Curve1D, Matrix3
from .cube import resample


def _head(t, what: str) -> list[str]:
    return ['<?xml version="1.0" encoding="UTF-8"?>',
            f'<ProcessList xmlns="urn:AMPAS:CLF:v3.0" id="urn:picture-viewer:{escape(t.id)}" name="{escape(t.id)}" compCLFversion="3.0">',
            f"  <Description>{escape(t.title)} ({what})</Description>"]


def curve_to_clf(t: Curve1D, size: int | None = None) -> str:
    ys = list(t.values) if t.inputs is None and size is None else resample(t.xs(), list(t.values), size or 1024)
    body = [f'  <LUT1D id="lut1d_{escape(t.id)}" inBitDepth="32f" outBitDepth="32f">',
            f"    <Description>role {escape(t.role)}; units {escape(t.units)}</Description>",
            f'    <Array dim="{len(ys)} 1">']
    body += [f"      {y:.8f}" for y in ys]
    body += ["    </Array>", "  </LUT1D>"]
    return "\n".join(_head(t, "1D curve") + body + ["</ProcessList>"]) + "\n"


def matrix_to_clf(t: Matrix3) -> str:
    body = ['  <Matrix inBitDepth="32f" outBitDepth="32f">', '    <Array dim="3 3 3">']
    body += ["      " + " ".join(f"{v:.8f}" for v in row) for row in t.rows()]
    body += ["    </Array>", "  </Matrix>"]
    return "\n".join(_head(t, "3x3 matrix, rows as stored") + body + ["</ProcessList>"]) + "\n"


def read_clf_values(text: str) -> tuple[tuple[int, ...], list[float]]:
    """(Array dim, numbers) of the first Array in a CLF document."""
    m = re.search(r'<Array dim="([\d ]+)">(.*?)</Array>', text, re.S)
    if not m:
        raise ValueError("no Array in CLF")
    return tuple(int(x) for x in m.group(1).split()), [float(x) for x in m.group(2).split()]
