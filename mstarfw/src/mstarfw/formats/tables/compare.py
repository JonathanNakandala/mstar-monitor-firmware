"""Table-by-table comparison of two table sets."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Table, TableSet
from .interpret import max_deviation


@dataclass
class TableDiff:
    id: str
    status: str  # identical | scaled | different | shape-differs
    max_error: float = 0.0
    mean_error: float = 0.0
    scale_factor: float | None = None
    ref_error_a: float | None = None
    ref_error_b: float | None = None
    note: str = ""


@dataclass
class Comparison:
    both: list[TableDiff]
    only_a: list[str]
    only_b: list[str]
    missing_a: dict[str, str]
    missing_b: dict[str, str]


def diff_tables(a: Table, b: Table) -> TableDiff:
    if a.shape != b.shape:
        return TableDiff(a.id, "shape-differs", note=f"{a.shape} against {b.shape}")
    ra = max_deviation(a)
    rb = max_deviation(b)
    if a.raw == b.raw:
        return TableDiff(a.id, "identical", ref_error_a=ra, ref_error_b=rb)
    va, vb = a.values, b.values
    errs = [abs(x - y) for x, y in zip(va, vb)]
    mx, mean = max(errs), sum(errs) / len(errs)
    den = sum(x * x for x in va)
    if den > 0 and a.shape != (4, 2):  # a scale factor means nothing for a primaries record
        k = sum(x * y for x, y in zip(va, vb)) / den
        lsb = 1e-6 if a.dtype == "f32" else 1.0 / (a.scale or 1.0)
        resid = max(abs(k * x - y) for x, y in zip(va, vb))
        if abs(k - 1) > 1e-6 and resid <= 2 * lsb * max(1.0, abs(k)):
            return TableDiff(a.id, "scaled", mx, mean, k, ra, rb)
    return TableDiff(a.id, "different", mx, mean, None, ra, rb)


def compare_sets(a: TableSet, b: TableSet) -> Comparison:
    ids = [i for i in a.tables if i in b.tables]
    return Comparison(both=[diff_tables(a.tables[i], b.tables[i]) for i in ids], only_a=[i for i in a.tables if i not in b.tables],
                      only_b=[i for i in b.tables if i not in a.tables], missing_a=a.missing, missing_b=b.missing)
