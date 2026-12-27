"""What a language-pack import costs in compressed bytes, and how to make it fit (library side of `strings cost`).

A compressed string partition (Dell 0820) is stored in a fixed slot. An edit changes the decoded container and so the
whole DEFLATE stream: the cost of an edit is not its text length but `size(stream with it) - size(stream without it)`,
measured by re-encoding with the stock compressor (`codecs.gzip133`, deterministic). Costs interact (shared dictionary
matches in the 32 KiB window, Huffman tables are rebuilt per block), so each edit is measured alone and all together and
the difference is reported. Ranking many edits uses zlib level 9 as a fast proxy (labelled approximate); every verdict
that decides "fits" is confirmed with gzip133.

Nothing here rewrites text on its own: `suggest` only proposes shorter forms and measures what they would save; `fit`
only chooses which of the user's edits to apply and says what it dropped. The container order is fixed (offset tables
are sequential, a length is the difference of two offsets), so the table cannot be reordered for a better dictionary.
"""

from __future__ import annotations

import copy
import zlib

from mstarfw.codecs import gzip133
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import langpack as lp
from mstarfw.formats.stringcatalog import Catalog
from mstarfw.formats.stringset import StringSet
from mstarfw.image import edit
from mstarfw.image.model import FirmwareImage

OVERHEAD = 8  # u32 decoded size + BE EF + CRC-16 around the stream (core.containers.build_partition_blob)
EXACT_LIMIT = 12  # edits per partition measured one by one with gzip133 (about 1 s each on the Dell); more use the proxy


def _stream(data: bytes, method: str) -> int:
    if method == "gzip133":
        return len(gzip133.compress(data, 9))
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 8)
    return len(c.compress(data) + c.flush())


def cells_of(img: FirmwareImage, cat: Catalog) -> list[dict]:
    """The cells the import would change, in file order: {id, language, group, from, to}."""
    ss = lp.string_set_of(img)
    rep = ss.apply(cat)
    return [dict(c, group=ss.locate(c["id"])[0].label) for c in rep["changed"]]


def subcat(cells: list[dict]) -> Catalog:
    cat = Catalog([])
    for c in cells:
        cat.set(c["id"], c["language"], c["to"])
    return cat


class Measurer:
    """Stream sizes of the string partitions with a subset of the edits applied."""

    def __init__(self, img: FirmwareImage):
        self.img, self.base = img, lp.string_set_of(img)
        self.cache: dict[tuple, int] = {}

    def apply(self, cells: list[dict]) -> StringSet:
        ss = copy.deepcopy(self.base)
        ss.apply(subcat(cells))
        return ss

    def sizes(self, cells: list[dict], method: str = "gzip133", labels: list[str] | None = None) -> dict[str, int]:
        ss = self.apply(cells)
        out = {}
        for g in ss.groups:
            if labels is not None and g.label not in labels:
                continue
            key = (g.label, method, tuple((c["id"], c["language"], c["to"]) for c in cells if c["group"] == g.label))
            if key not in self.cache:
                self.cache[key] = _stream(g.container.serialise(), method)
            out[g.label] = self.cache[key]
        return out


def _slot(img: FirmwareImage, label: str) -> int | None:
    return img.part(int(label, 16)).slot


def analyse(img: FirmwareImage, cat: Catalog, cells: list[dict], *, exact_limit: int = EXACT_LIMIT) -> dict:
    """Per-edit marginal cost, the whole-import cost with the interaction term, and the slot budget per partition."""
    m = Measurer(img)
    labels = sorted({c["group"] for c in cells})
    groups, edits = {}, []
    for label in labels:
        mine = [c for c in cells if c["group"] == label]
        p = img.part(int(label, 16))
        slot = _slot(img, label)
        base = _stream(p.content, "gzip133")
        base_proxy = _stream(p.content, "zlib")
        together = m.sizes(mine, labels=[label])[label]
        method = "gzip133" if len(mine) <= exact_limit else "zlib-proxy"
        alone = []
        for c in mine:
            s = m.sizes([c], "gzip133" if method == "gzip133" else "zlib", [label])[label]
            d = s - (base if method == "gzip133" else base_proxy)
            alone.append(d)
            edits.append({"id": c["id"], "language": c["language"], "group": label, "old_bytes": len(lp.encode_text(c["from"])),
                          "new_bytes": len(lp.encode_text(c["to"])), "alone_cost": d, "method": method,
                          "alone_over": slot is not None and base + OVERHEAD + d > slot})
        need = together + OVERHEAD
        over = slot is not None and need > slot
        groups[label] = {"slot": slot, "stored_stream": len(p.stream) if p.stream is not None else None, "base_stream": base,
                         "need_before": base + OVERHEAD, "free_before": None if slot is None else slot - base - OVERHEAD,
                         "together_stream": together, "together_cost": together - base, "sum_of_alone": sum(alone),
                         "interaction": (together - base) - sum(alone) if method == "gzip133" else None, "need_after": need,
                         "headroom_after": None if slot is None else slot - need, "over": over, "edits": len(mine),
                         "first_over_edit": _first_over(m, mine, label, slot, method) if over else None,
                         "reproduces_stored": p.stream is not None and base == len(p.stream)}
    return {"groups": groups, "edits": edits, "method_note": "alone = size(with this edit only) - size(stock); together = all edits; "
            "interaction = together - sum(alone) (deflate window matches and per-block Huffman tables)"}


def _first_over(m: Measurer, mine: list[dict], label: str, slot: int, method: str) -> dict:
    """Smallest prefix of the edits, in file order, that no longer fits (bisection)."""
    meth = "gzip133" if method == "gzip133" else "zlib"
    lo, hi = 1, len(mine)  # prefix of hi edits is over
    while lo < hi:
        mid = (lo + hi) // 2
        if m.sizes(mine[:mid], meth, [label])[label] + OVERHEAD > slot:
            hi = mid
        else:
            lo = mid + 1
    return {"index": lo - 1, "id": mine[lo - 1]["id"], "language": mine[lo - 1]["language"]}


# ---- suggestions -----------------------------------------------------------------------------------------------


def suggest(img: FirmwareImage, cells: list[dict], label: str, *, limit: int = 40) -> dict:
    """Shortening candidates ranked by characters lost per byte saved, and the smallest set that makes `label` fit.
    Savings are measured with the proxy per candidate and the chosen set is verified with gzip133."""
    m = Measurer(img)
    slot = _slot(img, label)
    mine = [c for c in cells if c["group"] == label]
    ss = m.base
    g = next(x for x in ss.groups if x.label == label)
    base_proxy = m.sizes(mine, "zlib", [label])[label]
    cands = []
    for c in mine[:limit]:
        li = next(i for i, lang in enumerate(g.langs) if c["language"] in (lang, ss.column(g, lang)))
        for kind, text in lp.shorten_candidates(c["to"], lp.abbreviation_vocab(ss, g, li)):
            alt = [dict(x, to=text) if x is c else x for x in mine]
            saves = base_proxy - m.sizes(alt, "zlib", [label])[label]
            if saves > 0:
                cands.append({"id": c["id"], "language": c["language"], "kind": kind, "from": c["to"], "to": text, "saves_bytes": saves,
                              "chars_removed": len(c["to"]) - len(text)})
    best: dict[tuple, dict] = {}
    for x in cands:
        k = (x["id"], x["language"])
        if k not in best or x["saves_bytes"] > best[k]["saves_bytes"]:
            best[k] = x
    ranked = sorted(best.values(), key=lambda x: (x["chars_removed"] / x["saves_bytes"], -x["saves_bytes"]))
    need = lambda cs: m.sizes(cs, "gzip133", [label])[label] + OVERHEAD  # noqa: E731
    chosen: list[dict] = []
    fits = slot is None or need(mine) <= slot
    for x in ranked:
        if fits:
            break
        chosen.append(x)
        sub = {(y["id"], y["language"]): y["to"] for y in chosen}
        fits = need([dict(c, to=sub.get((c["id"], c["language"]), c["to"])) for c in mine]) <= slot
    final = need([dict(c, to={(y["id"], y["language"]): y["to"] for y in chosen}.get((c["id"], c["language"]), c["to"])) for c in mine])
    res = {"candidates": ranked, "chosen": chosen, "fits_with_chosen": fits, "need_with_chosen": final,
           "headroom_with_chosen": None if slot is None else slot - final}
    if not fits:
        res["drop_instead"] = _drop_set(m, mine, label, slot)
    return res


def _drop_set(m: Measurer, mine: list[dict], label: str, slot: int) -> list[dict]:
    """Edits to leave out so the rest fits: keep the cheapest first (proxy cost alone), verified with gzip133."""
    base = m.sizes([], "zlib", [label]).get(label, 0)
    costs = sorted((m.sizes([c], "zlib", [label])[label] - base, i) for i, c in enumerate(mine))
    pri = [(mine[i]["id"], mine[i]["language"]) for _, i in costs]
    _, dropped = fit(m.img, mine, pri)
    by = {(mine[i]["id"], mine[i]["language"]): c for c, i in costs}
    return [{"id": d["id"], "language": d["language"], "cost": by[(d["id"], d["language"])]} for d in dropped]


# ---- fit: choose which of the user's edits to apply ------------------------------------------------------------


def fit(img: FirmwareImage, cells: list[dict], priority: list[tuple[str, str | None]] | None = None) -> tuple[list[dict], list[dict]]:
    """Keep edits in priority order (default: file order) while their partition still fits; drop the rest and say why.
    Returns (kept in file order, dropped with their cost). Text is never changed."""
    def rank(ic):
        i, c = ic
        for r, (key, lang) in enumerate(priority or []):
            if c["id"] == key and lang in (None, c["language"]):
                return (r, i)
        return (len(priority or []), i)

    m = Measurer(img)
    order = [c for _, c in sorted(enumerate(cells), key=rank)]
    kept: list[dict] = []
    dropped: list[dict] = []
    method = "gzip133" if len(cells) <= EXACT_LIMIT else "zlib"
    for c in order:
        slot = _slot(img, c["group"])
        trial = kept + [c]
        if slot is None or m.sizes(trial, method, [c["group"]])[c["group"]] + OVERHEAD <= slot:
            kept = trial
        else:
            dropped.append(dict(c, reason="does not fit the slot after the higher-priority edits"))
    while method == "zlib":  # the proxy may differ from gzip133: confirm exactly, dropping the lowest priority first
        bad = [lab for lab, s in m.sizes(kept, "gzip133").items() if _slot(img, lab) is not None and s + OVERHEAD > _slot(img, lab)]
        if not bad:
            break
        last = next(c for c in reversed([x for x in order if x in kept]) if c["group"] in bad)
        kept.remove(last)
        dropped.append(dict(last, reason="gzip133 needed more than the proxy predicted"))
    pos = {id(c): i for i, c in enumerate(cells)}
    return sorted(kept, key=lambda c: pos[id(c)]), dropped


# ---- encoders and slot growth ----------------------------------------------------------------------------------


def encoders(data: bytes, stock_stream: int | None = None) -> list[dict]:
    """Sizes of equivalent DEFLATE encodings of `data`. Only gzip133 -9 is the stock encoder [C]; the others are valid raw
    DEFLATE but whether the firmware inflater accepts every stream layout is [U] (the stock stream is reproduced by
    gzip133 byte for byte)."""
    rows = [{"encoder": "gzip133 -9 (stock)", "size": len(gzip133.compress(data, 9)), "stock": True}]
    for level in (9, 6, 1):
        for mem in (8, 9):
            for strat, name in ((zlib.Z_DEFAULT_STRATEGY, "default"), (zlib.Z_FILTERED, "filtered")):
                c = zlib.compressobj(level, zlib.DEFLATED, -15, mem, strat)
                rows.append({"encoder": f"zlib level {level} mem {mem} {name}", "size": len(c.compress(data) + c.flush()), "stock": False})
    return sorted(rows, key=lambda r: r["size"])


def smallest_stream(data: bytes) -> bytes:
    """The smallest raw DEFLATE stream among the stock encoder and zlib variants (opt-in, not stock)."""
    best = gzip133.compress(data, 9)
    for mem in (8, 9):
        for strat in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED):
            c = zlib.compressobj(9, zlib.DEFLATED, -15, mem, strat)
            s = c.compress(data) + c.flush()
            if len(s) < len(best):
                best = s
    return best


def slot_growth(img: FirmwareImage, label: str, data: bytes, stream_len: int) -> dict:
    """Can partition `label` grow? Free bytes after its slot, and what a resize (later partitions shifting) would touch."""
    from mstarfw.image import preflight

    lay = img.layout_of()
    ident = int(label, 16)
    addr, length = lay[ident]
    after = sorted((a, i) for i, (a, _) in lay.items() if a > addr)
    nxt = after[0] if after else None
    free = (nxt[0] - (addr + length)) if nxt else None
    out = {"slot": length, "next_partition": f"{nxt[1]:04x}" if nxt else None, "free_after_slot": free,
           "needs": stream_len + OVERHEAD, "growth": max(0, stream_len + OVERHEAD - length)}
    try:
        res = edit.replace_partition(img, ident, data, allow_resize=True, acknowledge_possible_signature=True)
        new = res.image
        lay2 = new.layout_of()
        out["moved"] = [f"{i:04x}" for i, (a, _) in sorted(lay2.items()) if i in lay and a != lay[i][0]]
        out["image_size_change"] = len(new.to_bytes()) - len(img.to_bytes())
        out["preflight"] = [{"id": c.id, "status": c.status, "detail": c.detail} for c in preflight.run(new.to_bytes())
                            if c.status != "PASS"]
    except MstarfwError as e:
        out["resize"] = f"refused: {e}"
    return out
