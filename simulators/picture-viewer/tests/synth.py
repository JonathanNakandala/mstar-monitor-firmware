"""Synthetic picture sets: small, deterministic, no firmware needed."""

from __future__ import annotations

import copy

from mstarfw.picture import references as ref

SHA = "ab" * 32


def _doc(tid, group, dtype, shape, scale, units, raw, values, offset=0x1000, found="model-exact", conf="exact", **extra):
    d = {"schema_version": 1, "kind": "mstarfw.picture_table", "id": tid, "title": tid, "group": group, "dtype": dtype, "shape": shape,
         "scale": scale, "units": units, "source": {"application_offset": offset, "run_time_address": offset + 0x203800, "found_by": found,
                                                    "confidence": conf, "note": "", "image_sha256": SHA}, "raw": raw, "values": values}
    d.update(extra)
    return d


def gamma(g: float, n: int = 64) -> dict:
    vals = [(i / (n - 1)) ** (1 / g) for i in range(n)]
    return _doc(f"gamma_{g}", "gamma", "u16", [n], 16320.0, "fraction", [round(v * 16320) for v in vals], [round(v * 16320) / 16320 for v in vals])


def degamma(g: float, n: int = 64) -> dict:
    vals = [(i / (n - 1)) ** g for i in range(n)]
    return _doc(f"degamma_{g}", "gamma", "u16", [n], 65280.0, "fraction", [round(v * 65280) for v in vals], [round(v * 65280) / 65280 for v in vals])


def pq(n: int = 64) -> dict:
    xs = [(i / (n - 1)) ** 2 for i in range(n)]
    vals = [ref.pq_eotf(x) for x in xs]
    return _doc("pq_eotf_lut0", "pq", "u32", [n], 4293918720.0, "fraction of 10000 nit", [round(v * 4e9) for v in vals], vals, inputs=xs,
                reference={"name": "pq_eotf", "values": vals, "max_abs_deviation": 0.0})


def matrix(tid: str, vals: list[float]) -> dict:
    return _doc(tid, "matrix", "f32", [3, 3], 1.0, "coefficient", list(vals), list(vals), matrix=[vals[0:3], vals[3:6], vals[6:9]],
                interpretation={"nearest_standard": "identity", "max_deviation": 0.0})


def primaries(tid: str, name: str = "BT.709", shift: float = 0.0) -> dict:
    pts = [c + (shift if i == 0 else 0) for i, xy in enumerate(ref.PRIMARIES[name]) for c in xy]
    return _doc(tid, "matrix", "f32", [4, 2], 1.0, "CIE xy (R, G, B, white)", pts, pts)


def overdrive(bump: float = 0.0) -> dict:
    vals = [min(1.0, max(0.0, (c * 8 + (r - c * 8 / 8) * 0.1) / 255 + bump)) for r in range(33) for c in range(32)]
    return _doc("overdrive_grid", "overdrive", "u8", [33, 32], 255.0, "output code / 255", [round(v * 255) for v in vals], vals)


def base_tables() -> list[dict]:
    return [gamma(2.2), gamma(2.4), degamma(2.2), pq(), primaries("gamut_srgb"), primaries("gamut_panel", "DCI-P3 (D65)"),
            matrix("ycc_set_00", [1, 0, 0, 0, 1, 0, 0, 0, 1]), overdrive(), _doc("fald_identity", "backlight", "u8", [32], 255.0, "x",
            list(range(32)), [i / 31 for i in range(32)])]


def make_set(fid: str, label: str, tables: list[dict] | None = None, not_found: dict | None = None) -> dict:
    return {"schema_version": 1, "kind": "picture-viewer.picture_set",
            "firmware": {"id": fid, "label": label, "family": "test", "image_name": f"{fid}.bin", "application_sha256": SHA, "application_size": 100},
            "tables": copy.deepcopy(tables if tables is not None else base_tables()), "not_found": not_found or {}}


def trio() -> list[dict]:
    """Three firmwares: a = base; b = base with a changed matrix, shifted panel red, different overdrive; c lacks pq and gamma 2.4."""
    a = make_set("a", "Firmware A")
    bt = base_tables()
    bt[6] = matrix("ycc_set_00", [1.02, 0, 0, 0, 0.97, 0, 0, 0, 1])
    bt[5] = primaries("gamut_panel", "DCI-P3 (D65)", shift=0.01)
    bt[7] = overdrive(0.02)
    b = make_set("b", "Firmware B", bt)
    ct = [t for t in base_tables() if t["id"] not in ("pq_eotf_lut0", "gamma_2.4")]
    c = make_set("c", "Firmware C", ct, {"pq_eotf_lut0": "not located"})
    return [a, b, c]
