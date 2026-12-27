"""Typed picture tables and the per-firmware PictureSet.

A table is built from one validated picture-table document (see schema/). `make_table` picks the subclass from the
table id and shape, so a new table family means one new class and one rule in `_kind_of`, nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import references as ref


@dataclass(frozen=True)
class Source:
    offset: int
    address: int | None
    found_by: str
    confidence: str
    note: str = ""


@dataclass(frozen=True)
class Table:
    """Base: the fields every table has. `values` are natural units, `raw` the stored numbers."""

    id: str
    title: str
    group: str
    dtype: str
    shape: tuple[int, ...]
    scale: float
    units: str
    source: Source
    raw: tuple[float, ...]
    values: tuple[float, ...]
    inputs: tuple[float, ...] | None = None
    family: str = "other"  # the small-multiple section this table belongs to
    extra: dict = field(default_factory=dict, compare=False)

    @property
    def kind(self) -> str:
        return type(self).__name__


@dataclass(frozen=True)
class Curve1D(Table):
    """A 1D curve: gamma or tone table, PQ or HLG reference, backlight curve, 1D LUT."""

    role: str = "other"  # encode | decode | pq_eotf | hlg_oetf | log | backlight | other

    def xs(self) -> list[float]:
        if self.inputs is not None:
            return list(self.inputs)
        n = len(self.values)
        return [i / (n - 1) for i in range(n)] if n > 1 else [0.0]

    def reference_values(self) -> dict[str, list[float]]:
        """Name -> reference curve sampled at this table's inputs (standards that fit the role, plus mstarfw's own reference)."""
        xs = self.xs()
        refs = {"encode": ref.ENCODE_REFS, "decode": ref.DECODE_REFS, "pq_eotf": ref.PQ_REFS}.get(self.role, {})
        out = {name: [f(x) for x in xs] for name, f in refs.items()}
        mref = self.extra.get("reference")
        if mref and mref.get("name") and self.role not in ("encode", "decode", "pq_eotf"):
            out[_MSTARFW_REF_NAMES.get(mref["name"], mref["name"])] = list(mref["values"])
        return out


_MSTARFW_REF_NAMES = {"tone_hlg": "BT.2100 HLG OETF (unscaled)", "tone_log100": "log10, 100:1 range (unscaled)",
                      "tone_log316": "log10, 316:1 range (unscaled)"}


@dataclass(frozen=True)
class Matrix3(Table):
    """A 3x3 matrix (YCC to RGB, preset gain, gamut matrix)."""

    interpretation: dict = field(default_factory=dict, compare=False)

    def rows(self) -> list[list[float]]:
        return [list(self.values[r * 3:(r + 1) * 3]) for r in range(3)]


@dataclass(frozen=True)
class Primaries(Table):
    """CIE xy of R, G, B and the white point (a 4x2 record)."""

    def points(self) -> list[tuple[float, float]]:
        v = self.values
        return [(v[2 * i], v[2 * i + 1]) for i in range(4)]

    def nearest(self) -> tuple[str, float]:
        return ref.nearest_primaries(self.points())


@dataclass(frozen=True)
class OverdriveGrid(Table):
    """Previous-code by current-code overdrive grid (33 x 32), output code / 255."""

    def rows(self) -> list[list[float]]:
        r, c = self.shape
        return [list(self.values[i * c:(i + 1) * c]) for i in range(r)]


@dataclass(frozen=True)
class Lut1D(Curve1D):
    """A 1D LUT with no standard reference (LUT 1, post LUT, select tables)."""


@dataclass(frozen=True)
class Opaque(Table):
    """Helper tables (exp, log, mantissa, counts): shown in the presence matrix, compared, never plotted."""


@dataclass
class Firmware:
    id: str
    label: str
    family: str = ""
    image_name: str = ""
    application_sha256: str = ""
    application_size: int = 0


@dataclass
class PictureSet:
    firmware: Firmware
    tables: dict[str, Table]
    not_found: dict[str, str] = field(default_factory=dict)


def _family_role(tid: str, group: str) -> tuple[str, str]:
    if tid.startswith("gamma_"):
        return "gamma_encode", "encode"
    if tid.startswith("degamma_"):
        return "gamma_decode", "decode"
    if tid == "pq_eotf_lut0":
        return "hdr_curves", "pq_eotf"
    if tid == "tone_hlg":
        return "hdr_curves", "hlg_oetf"
    if tid.startswith("tone_"):
        return "hdr_curves", "log"
    if tid in ("lut1_static", "nits_to_pq"):
        return "hdr_curves", "other"
    if group == "backlight":
        return "backlight", "backlight"
    if tid.startswith("select_table") or tid == "vivid_post_lut":
        return "post_luts", "other"
    return "helper", "other"


def make_table(doc: dict) -> Table:
    """Build the typed table for one picture-table document (already schema-validated)."""
    s = doc["source"]
    src = Source(s["application_offset"], s.get("run_time_address"), s["found_by"], s["confidence"], s.get("note", ""))
    shape = tuple(doc["shape"])
    common = dict(id=doc["id"], title=doc.get("title", doc["id"]), group=doc["group"], dtype=doc["dtype"], shape=shape,
                  scale=float(doc["scale"]), units=doc["units"], source=src, raw=tuple(doc["raw"]), values=tuple(doc["values"]),
                  inputs=tuple(doc["inputs"]) if "inputs" in doc else None, extra={"reference": doc.get("reference")})
    tid, group = doc["id"], doc["group"]
    if group == "overdrive" and len(shape) == 2:
        return OverdriveGrid(family="overdrive", **common)
    if shape == (4, 2) and doc["dtype"] == "f32":
        return Primaries(family="primaries", **common)
    if shape == (3, 3):
        fam = "matrices_ycc" if tid.startswith(("rom_csc", "ycc_set")) else "matrices_preset"
        return Matrix3(family=fam, interpretation=doc.get("interpretation", {}), **common)
    if len(shape) == 1 and group in ("gamma", "tone", "hdr", "pq", "backlight") and shape[0] >= 16:
        fam, role = _family_role(tid, group)
        cls = Lut1D if role == "other" else Curve1D
        return cls(family=fam, role=role, **common)
    return Opaque(family="helper", **common)
