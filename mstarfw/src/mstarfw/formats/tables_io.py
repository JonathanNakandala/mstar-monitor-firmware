"""Standard-format writers and readers for `tables.Table`: CSV, JSON, Adobe/Resolve .cube, NumPy .npy.

No printing. Every writer returns text or bytes; `write_all` is the only function that touches the disk and it writes
below the directory it is given, never over an existing file.
"""

from __future__ import annotations

import ast
import csv
import io
import json
import re
import struct
from pathlib import Path

from mstarfw.formats import tables as T
from mstarfw.core.errors import FormatError, RefusedError

JSON_SCHEMA_VERSION = 1


def _slug(s: str) -> str:
    s = s.split("(")[0].strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "value"


# ---------------------------------------------------------------------------------------------------- CSV


def to_csv(t: T.Table) -> str:
    """CSV with a header row; the units are part of the value column name (full units are in the JSON)."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    unit = _slug(t.units)
    ref = T.reference_values(t)
    if len(t.shape) == 1:
        head = ["index", "input_fraction", f"raw_{t.dtype}", f"value_{unit}"]
        if ref is not None:
            head.append("reference_value")
        w.writerow(head)
        xs = t.inputs()
        for i, (x, r, v) in enumerate(zip(xs, t.raw, t.values)):
            row = [i, f"{x:.9g}", r, f"{v:.12g}"]
            if ref is not None:
                row.append(f"{ref[i]:.12g}")
            w.writerow(row)
    else:
        rows, cols = t.shape
        head = ["row", "column", f"raw_{t.dtype}", f"value_{unit}"]
        if t.id == "overdrive_grid":
            head = ["previous_index", "current_index", "previous_code", "current_code", f"raw_{t.dtype}", f"value_{unit}"]
        w.writerow(head)
        for r in range(rows):
            for c in range(cols):
                i = r * cols + c
                lead = [r, c]
                if t.id == "overdrive_grid":
                    lead += [min(r * 8, 255), min(c * 8, 255)]
                w.writerow(lead + [t.raw[i], f"{t.values[i]:.12g}"])
    return out.getvalue()


def from_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


# ---------------------------------------------------------------------------------------------------- JSON


def to_json_obj(t: T.Table, image_sha256: str | None = None) -> dict:
    ref = T.reference_values(t)
    obj = {
        "schema_version": JSON_SCHEMA_VERSION,
        "kind": "mstarfw.picture_table",
        "id": t.id,
        "title": t.title,
        "group": t.group,
        "dtype": t.dtype,
        "shape": list(t.shape),
        "scale": t.scale,
        "units": t.units,
        "source": {"application_offset": t.offset, "run_time_address": t.ram, "found_by": t.found_by, "confidence": t.confidence,
                   "note": t.note, "image_sha256": image_sha256},
        "raw": list(t.raw),
        "values": list(t.values),
    }
    if t.xs is not None:
        obj["inputs"] = list(t.xs)
    if ref is not None:
        obj["reference"] = {"name": t.reference, "values": ref, "max_abs_deviation": T.max_deviation(t)}
    interp = T.interpret(t)
    if interp:
        obj["interpretation"] = interp
    if t.shape == (3, 3) or len(t.shape) == 2:
        obj["matrix"] = [list(t.values[r * t.shape[1]:(r + 1) * t.shape[1]]) for r in range(t.shape[0])]
    return obj


def to_json(t: T.Table, image_sha256: str | None = None) -> str:
    return json.dumps(to_json_obj(t, image_sha256), indent=1) + "\n"


# ---------------------------------------------------------------------------------------------------- .cube


def cube_1d(title: str, channels: list[list[float]], comment: str = "") -> str:
    """Adobe/Resolve 1D LUT text. `channels` is one list (copied to R, G, B) or three lists; values must lie in 0..1."""
    if len(channels) == 1:
        channels = channels * 3
    n = len(channels[0])
    if len(channels) != 3 or any(len(c) != n for c in channels) or n < 2:
        raise FormatError("a 1D .cube needs one or three equal-length channels of at least 2 entries")
    for c in channels:
        if min(c) < -1e-9 or max(c) > 1 + 1e-9:
            raise RefusedError("values leave the 0..1 range a .cube holds; use csv, json or npy for this table")
    lines = [f'TITLE "{title}"']
    lines += [f"# {ln}" for ln in comment.splitlines() if ln]
    lines += [f"LUT_1D_SIZE {n}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    for i in range(n):
        lines.append(" ".join(f"{min(1.0, max(0.0, c[i])):.10f}" for c in channels))
    return "\n".join(lines) + "\n"


def cube_3d(title: str, size: int, rgb: list[tuple[float, float, float]], comment: str = "") -> str:
    """3D LUT text; `rgb` has size**3 entries, red varying fastest (the .cube convention)."""
    if len(rgb) != size**3 or size < 2:
        raise FormatError("a 3D .cube needs size**3 entries")
    lines = [f'TITLE "{title}"']
    lines += [f"# {ln}" for ln in comment.splitlines() if ln]
    lines += [f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    lines += [" ".join(f"{v:.10f}" for v in e) for e in rgb]
    return "\n".join(lines) + "\n"


def read_cube(text: str) -> dict:
    """Parse a .cube: {'title', 'dim': 1 or 3, 'size', 'domain_min', 'domain_max', 'rows': [(r, g, b), ...]}."""
    out: dict = {"title": "", "dim": 0, "size": 0, "domain_min": (0.0, 0.0, 0.0), "domain_max": (1.0, 1.0, 1.0), "rows": []}
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        key = ln.split()[0]
        if key == "TITLE":
            out["title"] = ln[5:].strip().strip('"')
        elif key == "LUT_1D_SIZE":
            out["dim"], out["size"] = 1, int(ln.split()[1])
        elif key == "LUT_3D_SIZE":
            out["dim"], out["size"] = 3, int(ln.split()[1])
        elif key == "DOMAIN_MIN":
            out["domain_min"] = tuple(float(x) for x in ln.split()[1:4])
        elif key == "DOMAIN_MAX":
            out["domain_max"] = tuple(float(x) for x in ln.split()[1:4])
        else:
            parts = ln.split()
            if len(parts) != 3:
                raise FormatError(f"bad .cube line: {ln!r}")
            out["rows"].append(tuple(float(x) for x in parts))
    want = out["size"] if out["dim"] == 1 else out["size"] ** 3
    if not out["dim"] or len(out["rows"]) != want:
        raise FormatError("the .cube does not hold the number of rows its size line states")
    return out


def table_cube(t: T.Table, resample: int = 4096) -> str:
    """.cube text of a 1D curve table. Non-uniform inputs are resampled linearly to `resample` points."""
    if len(t.shape) != 1 or t.group not in ("gamma", "tone", "hdr", "pq", "backlight") or t.dtype not in ("u8", "u16", "u32") or t.count < 16:
        raise RefusedError(f"{t.id} is not a 1D LUT")
    vals = list(t.values)
    comment = f"{t.title}\nmstarfw table {t.id}, application offset {t.offset:#x}\nunits: {t.units}"
    if t.xs is not None:
        xs = list(t.xs)
        vals = _resample(xs, vals, resample)
        comment += f"\nresampled linearly from {t.count} non-uniform points to {resample}"
    return cube_1d(t.id, [vals], comment)


def _resample(xs: list[float], ys: list[float], n: int) -> list[float]:
    out, j = [], 0
    for i in range(n):
        x = i / (n - 1)
        while j + 2 < len(xs) and xs[j + 1] < x:
            j += 1
        x0, x1 = xs[j], xs[j + 1]
        f = 0.0 if x1 == x0 else min(1.0, max(0.0, (x - x0) / (x1 - x0)))
        out.append(ys[j] + (ys[j + 1] - ys[j]) * f)
    return out


# ---------------------------------------------------------------------------------------------------- npy


def npy_bytes(values, shape: tuple[int, ...], descr: str = "<f8") -> bytes:
    """A NumPy .npy (format 1.0), C order, without importing numpy."""
    code = {"<f8": "d", "<i8": "q"}[descr]
    n = 1
    for s in shape:
        n *= s
    if len(values) != n:
        raise FormatError("npy: value count does not match the shape")
    shp = "(" + ", ".join(str(s) for s in shape) + ("," if len(shape) == 1 else "") + ")"
    header = f"{{'descr': '{descr}', 'fortran_order': False, 'shape': {shp}, }}"
    pad = (64 - (10 + len(header) + 1) % 64) % 64
    header = header + " " * pad + "\n"
    return b"\x93NUMPY\x01\x00" + struct.pack("<H", len(header)) + header.encode("latin1") + struct.pack(f"<{n}{code}", *values)


def read_npy(data: bytes) -> tuple[tuple[int, ...], list]:
    if data[:6] != b"\x93NUMPY" or data[6] != 1:
        raise FormatError("not a version 1 .npy")
    (hl,) = struct.unpack_from("<H", data, 8)
    meta = ast.literal_eval(data[10:10 + hl].decode("latin1"))
    code = {"<f8": "d", "<i8": "q"}[meta["descr"]]
    shape = tuple(meta["shape"])
    n = 1
    for s in shape:
        n *= s
    return shape, list(struct.unpack_from(f"<{n}{code}", data, 10 + hl))


# ---------------------------------------------------------------------------------------------------- references


def reference_curves(points: int = 4096) -> dict[str, list[tuple[float, float]]]:
    """Standard curves for plotting a table against its ideal: (input, output) pairs, 0..1."""
    xs = [i / (points - 1) for i in range(points)]
    return {
        "pq_eotf_st2084": [(x, T.pq_eotf(x)) for x in xs],
        "pq_inverse_eotf_st2084": [(x, T.pq_inverse_eotf(x)) for x in xs],
        "hlg_oetf_bt2100": [(x, T.hlg_oetf(x)) for x in xs],
        "srgb_oetf": [(x, T.srgb_oetf(x)) for x in xs],
        "srgb_eotf": [(x, T.srgb_eotf(x)) for x in xs],
        "bt709_oetf": [(x, T.bt709_oetf(x)) for x in xs],
    }


def reference_csv(pairs: list[tuple[float, float]]) -> str:
    return "input_fraction,output_fraction\n" + "".join(f"{x:.9g},{y:.12g}\n" for x, y in pairs)


# ---------------------------------------------------------------------------------------------------- write to disk

FORMATS = ("csv", "json", "cube", "npy")


def write_all(ts: T.TableSet, out: Path, formats: tuple[str, ...] = ("csv", "json"), image_sha256: str | None = None, force: bool = False,
              ids: set[str] | None = None) -> dict:
    """Write every table (or `ids`) below `out` and return the manifest dict (also written as manifest.json)."""
    for f in formats:
        if f not in FORMATS:
            raise FormatError(f"unknown format {f!r}; choose from {', '.join(FORMATS)}")
    out = Path(out)
    if out.exists() and any(out.iterdir()) and not force:
        raise RefusedError(f"{out} is not empty; use --force")
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "references").mkdir(exist_ok=True)
    files: list[dict] = []
    skipped: list[dict] = []

    def put(rel: str, data: str | bytes) -> None:
        p = (out / rel).resolve()
        if out.resolve() not in p.parents:
            raise RefusedError("refusing to write outside the output directory")
        p.write_bytes(data.encode() if isinstance(data, str) else data)
        files.append({"path": rel})

    for tid, t in ts.tables.items():
        if ids is not None and tid not in ids:
            continue
        for f in formats:
            if f == "csv":
                put(f"tables/{tid}.csv", to_csv(t))
            elif f == "json":
                put(f"tables/{tid}.json", to_json(t, image_sha256))
            elif f == "cube":
                try:
                    put(f"tables/{tid}.cube", table_cube(t))
                except RefusedError as e:
                    skipped.append({"id": tid, "format": "cube", "reason": str(e)})
            elif f == "npy":
                put(f"tables/{tid}.npy", npy_bytes(t.values, t.shape))
                n = 1
                for dim in t.shape:
                    n *= dim
                raw_shape = t.shape if n == len(t.raw) else (len(t.raw),)  # the packed post LUT stores 320 bytes for 256 values
                put(f"tables/{tid}.raw.npy", npy_bytes([float(x) if isinstance(x, float) else int(x) for x in t.raw], raw_shape, "<f8" if t.dtype == "f32" else "<i8"))
    for name, pairs in reference_curves().items():
        put(f"references/{name}.csv", reference_csv(pairs))
        if "cube" in formats and name in ("pq_inverse_eotf_st2084", "hlg_oetf_bt2100", "srgb_oetf", "srgb_eotf", "bt709_oetf", "pq_eotf_st2084"):
            put(f"references/{name}.cube", cube_1d(name, [[y for _x, y in pairs]], "standard reference curve"))
    manifest = {
        "schema_version": JSON_SCHEMA_VERSION,
        "kind": "mstarfw.tables_manifest",
        "image_sha256": image_sha256,
        "application_size": ts.app_size,
        "run_time_base": ts.base,
        "tables": [{"id": tid, "offset": t.offset, "run_time_address": t.ram, "shape": list(t.shape), "dtype": t.dtype, "found_by": t.found_by,
                    "confidence": t.confidence, "note": t.note, "max_deviation_from_reference": T.max_deviation(t)}
                   for tid, t in ts.tables.items() if ids is None or tid in ids],
        "not_found": ts.missing,
        "skipped": skipped,
        "files": files,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest
