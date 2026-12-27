"""`find_tables`: run the finders in dependency order over an inflated application."""

from __future__ import annotations

from .finders_gamma import _find_gamma_family, _find_model_exact, _find_small_table, _find_ycc, _find_rom_csc, _find_gamut
from .finders_lut import (_find_signature, _find_pow_block, _find_pq_block, _find_fald, _find_overdrive,
                          _find_preset_block)
from .model import BASE_DELL, TableSet
from .scan import _Ctx


_FINDERS = {
    "gamma_family": ("fam", _find_gamma_family), "model_exact": ("each", _find_model_exact), "anchor_small_table": ("each", _find_small_table),
    "ycc": ("each", _find_ycc), "rom_csc": ("each", _find_rom_csc), "gamut": ("each", _find_gamut), "signature": ("each", _find_signature),
    "pow_block": ("fam", _find_pow_block), "pq_block": ("fam", _find_pq_block), "fald": ("each", _find_fald), "overdrive": ("each", _find_overdrive),
    "preset_block": ("each", _find_preset_block),
}
# order matters where one finder anchors on another
_ORDER = ["gamma_family", "model_exact", "anchor_small_table", "ycc", "rom_csc", "gamut", "signature", "pow_block", "pq_block", "fald", "overdrive", "preset_block"]


def find_tables(app: bytes, base: int = BASE_DELL, only: set[str] | None = None) -> TableSet:
    """Locate and decode every catalogued table in the inflated application `app`.

    `base` maps file offsets to run-time addresses for reporting only (`Application.base` is the file's own; the
    default is the one of nearly every image seen). `only` limits the result to these table ids.
    """
    c = _Ctx(app, base)
    ran: set[str] = set()
    for name in _ORDER:
        kind, fn = _FINDERS[name]
        descs = [d for d in c.cat.values() if d.finder == name and not d.template]
        if kind == "fam":
            if name not in ran:
                ran.add(name)
                fn(c, descs[0] if descs else None)
        else:
            for d in descs:
                if name == "signature" and d.id in c.found:
                    continue
                fn(c, d)
    for d in c.cat.values():
        if d.finder == "none":
            c.miss(d.id, "not a data table: " + d.what)
    if only is not None:
        c.found = {k: v for k, v in c.found.items() if k in only}
        c.missing = {k: v for k, v in c.missing.items() if k in only}
    return TableSet(tables=c.found, missing=c.missing, app_size=len(app), base=base)
