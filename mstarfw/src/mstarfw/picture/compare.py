"""Comparison layer: the same table across N firmwares, differences, and deviation from reference curves."""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Curve1D, Matrix3, OverdriveGrid, PictureSet, Primaries, Table

FAMILY_ORDER = ["gamma_encode", "gamma_decode", "hdr_curves", "backlight", "post_luts", "matrices_ycc", "matrices_preset",
                "primaries", "overdrive", "helper", "other"]


@dataclass
class Variant:
    """Firmwares whose table has exactly the same stored bytes."""

    members: list[str]
    table: Table


@dataclass
class TableComparison:
    id: str
    family: str
    present: list[str]
    absent: list[str]
    variants: list[Variant]
    max_diff: float = 0.0  # largest |value difference| of any variant against the first, natural units
    status: str = "identical"  # identical | differs | partial (absent somewhere, same elsewhere) | partial-differs

    def variant_of(self, fw: str) -> int | None:
        for i, v in enumerate(self.variants):
            if fw in v.members:
                return i
        return None


@dataclass
class Comparison:
    firmwares: list[str]
    labels: dict[str, str]
    rows: list[TableComparison] = field(default_factory=list)

    def family(self, fam: str) -> list[TableComparison]:
        return [r for r in self.rows if r.family == fam]


def _max_diff(a: Table, b: Table) -> float:
    if a.shape != b.shape:
        return float("inf")
    return max((abs(x - y) for x, y in zip(a.values, b.values)), default=0.0)


def compare(sets: list[PictureSet]) -> Comparison:
    ids = [s.firmware.id for s in sets]
    cmp = Comparison(ids, {s.firmware.id: s.firmware.label for s in sets})
    order: list[str] = []
    for s in sets:
        order += [t for t in s.tables if t not in order]
    for tid in order:
        present = [s.firmware.id for s in sets if tid in s.tables]
        variants: list[Variant] = []
        for s in sets:
            t = s.tables.get(tid)
            if t is None:
                continue
            for v in variants:
                if v.table.shape == t.shape and v.table.raw == t.raw:
                    v.members.append(s.firmware.id)
                    break
            else:
                variants.append(Variant([s.firmware.id], t))
        absent = [i for i in ids if i not in present]
        md = max((_max_diff(variants[0].table, v.table) for v in variants[1:]), default=0.0)
        differs = len(variants) > 1
        status = ("partial-differs" if differs else "partial") if absent else ("differs" if differs else "identical")
        cmp.rows.append(TableComparison(tid, variants[0].table.family, present, absent, variants, md, status))
    cmp.rows.sort(key=lambda r: (FAMILY_ORDER.index(r.family) if r.family in FAMILY_ORDER else 99))
    return cmp


def deviation(t: Curve1D) -> dict[str, tuple[float, float]]:
    """Reference name -> (max, mean) absolute difference between the table and the reference curve."""
    out = {}
    for name, ys in t.reference_values().items():
        errs = [abs(a - b) for a, b in zip(t.values, ys)]
        out[name] = (max(errs), sum(errs) / len(errs))
    return out


def best_reference(t: Curve1D) -> tuple[str, float] | None:
    d = deviation(t)
    if not d:
        return None
    name = min(d, key=lambda k: d[k][0])
    return name, d[name][0]


def matrix_delta(a: Matrix3, b: Matrix3) -> list[list[float]]:
    return [[y - x for x, y in zip(ra, rb)] for ra, rb in zip(a.rows(), b.rows())]


def summary(cmp: Comparison) -> list[tuple[str, str]]:
    """(evidence tag, sentence) lines saying what differs. Tags: C measured from the stored bytes, I inference."""
    out: list[tuple[str, str]] = []
    n = len(cmp.firmwares)
    ident = [r for r in cmp.rows if r.status == "identical"]
    out.append(("C", f"{len(cmp.rows)} tables across {n} firmwares: {len(ident)} identical in every firmware, "
                     f"{sum(r.status == 'differs' for r in cmp.rows)} present everywhere but different, "
                     f"{sum(r.status.startswith('partial') for r in cmp.rows)} missing from at least one firmware."))
    for r in cmp.rows:
        if r.status in ("differs", "partial-differs"):
            groups = "; ".join("{" + ", ".join(cmp.labels[m] for m in v.members) + "}" for v in r.variants)
            how = f"largest difference {r.max_diff:.4g}" if r.max_diff != float("inf") else "different shapes"
            weak = sorted({v.table.source.confidence for v in r.variants} - {"exact"})
            if weak:  # a difference that rests on a guess is not evidence of different tuning
                out.append(("U", f"{r.id} reads differently ({how}): {groups}; the finder confidence is {', '.join(weak)}, so this is "
                                 "not established as a real difference between the firmwares."))
            else:
                out.append(("C", f"{r.id} has {len(r.variants)} variants ({how}): {groups}."))
    for fw in cmp.firmwares:
        miss = [r.id for r in cmp.rows if fw in r.absent]
        if miss:
            out.append(("C", f"{cmp.labels[fw]} lacks {len(miss)} tables the others have (finder did not locate them): {', '.join(miss[:12])}"
                             f"{' ...' if len(miss) > 12 else ''}."))
    for r in cmp.family("primaries"):
        for v in r.variants:
            p = v.table
            if isinstance(p, Primaries) and r.id == "gamut_panel":
                name, dev = p.nearest()
                out.append(("C", f"Panel primaries of {', '.join(cmp.labels[m] for m in v.members)}: nearest standard {name} "
                                 f"(max xy difference {dev:.4f}); white point ({p.points()[3][0]:.4f}, {p.points()[3][1]:.4f})."))
    for r in cmp.family("overdrive"):
        if r.status == "identical":
            out.append(("C", "The overdrive grid is byte-identical in every firmware where it was found."))
            out.append(("I", "So it is a default or library table, not panel-specific tuning."))
    for r in cmp.rows:
        t = r.variants[0].table
        if isinstance(t, Curve1D) and r.id in ("pq_eotf_lut0", "tone_hlg"):
            b = best_reference(t)
            if b:
                out.append(("C", f"{r.id}: closest reference {b[0]}, max deviation {b[1]:.2e} (fraction of full scale)."))
    return out


def overdrive_delta(a: OverdriveGrid, b: OverdriveGrid) -> list[list[float]]:
    return [[y - x for x, y in zip(ra, rb)] for ra, rb in zip(a.rows(), b.rows())]
