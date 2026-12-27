"""Export bridges: .cube and CLF for curves, CLF for matrices, ICC for primaries plus a gamma table, JSON for the canonical form."""

from __future__ import annotations

from pathlib import Path

from ..model import Curve1D, Matrix3, PictureSet, Primaries
from . import clf, cube, icc, json_out

FORMATS = ("cube", "clf", "icc", "json")


def export(ps: PictureSet, fmt: str, out: Path, ids: set[str] | None = None, trc: str = "degamma_2.2", size: int | None = None) -> list[Path]:
    """Write `ps` below `out` in `fmt`; return the files written. Tables a format cannot carry are skipped, not guessed."""
    out.mkdir(parents=True, exist_ok=True)
    fid = ps.firmware.id
    written: list[Path] = []

    def put(name: str, data: str | bytes) -> None:
        p = out / name
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        written.append(p)

    if fmt == "json":
        put(f"{fid}.picture_set.json", json_out.set_to_json(ps))
        return written
    if fmt == "icc":
        curve = ps.tables.get(trc)
        if not isinstance(curve, Curve1D):
            raise ValueError(f"{fid} has no curve table {trc!r} for the ICC tone response curve")
        for t in ps.tables.values():
            if isinstance(t, Primaries) and (ids is None or t.id in ids):
                put(f"{fid}.{t.id}.{trc}.icc", icc.build_profile(t, curve, f"{ps.firmware.label} {t.id} with {trc}"))
        return written
    for t in ps.tables.values():
        if ids is not None and t.id not in ids:
            continue
        if fmt == "cube" and isinstance(t, Curve1D):
            put(f"{fid}.{t.id}.cube", cube.to_cube(t, size))
        elif fmt == "clf" and isinstance(t, Curve1D):
            put(f"{fid}.{t.id}.clf", clf.curve_to_clf(t, size))
        elif fmt == "clf" and isinstance(t, Matrix3):
            put(f"{fid}.{t.id}.clf", clf.matrix_to_clf(t))
    return written
