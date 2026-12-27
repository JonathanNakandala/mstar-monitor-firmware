"""Flash map: where every region of an image sits, how big it is, how well it compresses, what is free, what is shared.

Built on `core.containers` (the same parser behind `mstarfw list`, so offsets and lengths agree with `list`) and on
`image.compare` for identity between images (partition hashes via `compare_partitions`, application runs via
`shared_run_map`). Opaque partitions (0109, 0817, 0827, d000) carry offsets and lengths only: no hashes, no bytes.
Free space is counted, never printed: the bytes of gaps and of the stretch after the trailer are only tallied as 0xFF or not.
"""

from __future__ import annotations

from mstarfw.codecs import resources
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.image import compare as cmp
from mstarfw.image import inputchip
from mstarfw.image.layout import FLASH_SIZE

KINDS = ("boot", "descriptor", "application", "resource", "partition", "opaque", "trailer", "free", "gap")


def extents(img: containers.Image) -> list[dict]:
    """Every region of the image in address order, contiguous from 0 to the file end: dicts name, kind, offset, length,
    inflated (None when not a stream), ratio (stored / inflated or None), note, part (id string or None), erased (0xFF byte count, gaps only)."""
    data, out = img.data, []

    def add(name, kind, off, length, **kw):
        if length > 0:
            out.append({"name": name, "kind": kind, "offset": off, "length": length, "inflated": kw.get("inflated"),
                        "ratio": round(length / kw["inflated"], 4) if kw.get("inflated") else None, "note": kw.get("note", ""),
                        "part": kw.get("part"), "erased": kw.get("erased")})

    def fill(upto, name):
        cur = out[-1]["offset"] + out[-1]["length"] if out else 0
        if upto > cur:
            add(name, "free" if data[cur:upto].count(0xFF) == upto - cur else "gap", cur, upto - cur, erased=data[cur:upto].count(0xFF),
                note="all 0xFF" if data[cur:upto].count(0xFF) == upto - cur else "not all 0xFF")

    add("boot-and-pm", "boot", 0, img.prefix, note="8051 stub, loader, PM code")
    add("descriptor", "descriptor", img.prefix, containers.PREFIX_LENGTH, note="partition table and descriptor")
    add("application", "application", img.app_start, img.end - img.app_start, inflated=len(img.app_content), note="deflate stream + 6 byte tail", part="application")
    for e in sorted(img.entries, key=lambda e: e.address):
        p = img.partitions[e.ident]
        fill(e.address, "gap")
        pid = f"{e.ident:04x}"
        if p.opaque_reason:
            add(f"partition {pid}", "opaque", e.address, e.length, note=f"opaque: {p.opaque_reason}", part=pid)
        else:
            c = cmp._content(p)
            kind = resources.detect(c) if c else None
            add(f"partition {pid}", "resource" if kind else "partition", e.address, e.length, part=pid,
                inflated=len(p.content) if p.compressed and p.content is not None else None,
                note=(kind or ("deflate" if p.compressed else "raw" + (f" ({inputchip.label(sha256(data))})" if e.ident == inputchip.IDENT else ""))))
    fill(img.trailer_at, "gap")
    add("trailer crc32", "trailer", img.trailer_at, 4, note="not used in this file: zeros" if img.trailer_unused else "CRC-32 of [0, trailer)")
    def rest(start, end):
        n = data[start:end].count(0xFF)
        add("after trailer", "free" if n == end - start else "gap", start, end - start, erased=n,
            note="all 0xFF" if n == end - start else f"{n:,} B are 0xFF, the rest is not parsed (content not shown)")

    at = len(data) - len(img.rest)
    for ident in sorted(img.loose, key=lambda i: img.partitions[i].entry.address):  # a partition whose length is in its own header
        p, e = img.partitions[ident], img.partitions[ident].entry
        if e.address < at:
            continue
        rest(at, e.address)
        kind = resources.detect(cmp._content(p) or b"")
        add(f"partition {ident:04x}", "resource" if kind else "partition", e.address, e.length, part=f"{ident:04x}",
            inflated=len(p.content) if p.compressed and p.content is not None else None, note=f"{kind or 'data'}; {img.loose[ident]}")
        at = e.address + e.length
    if img.whole_file_crc:
        rest(at, len(data) - 4)
        add("whole-file crc32", "trailer", len(data) - 4, 4, note="CRC-32 of everything before it" + ("" if img.checks["whole_file_crc32"] else ": does not match"))
    else:
        rest(at, len(data))
    return out


def totals(ext: list[dict], file_size: int) -> dict:
    stored = sum(e["length"] for e in ext if e["inflated"])
    inflated = sum(e["inflated"] for e in ext if e["inflated"])
    free = sum(e["erased"] or 0 for e in ext)
    return {"file_size": file_size, "used": file_size - free, "free_erased": free,
            "unclassified_gap": sum(e["length"] - (e["erased"] or 0) for e in ext if e["kind"] == "gap"), "compressed_stored": stored,
            "compressed_inflated": inflated, "ratio": round(stored / inflated, 4) if inflated else None,
            "flash_capacity": FLASH_SIZE, "flash_dump": file_size == FLASH_SIZE,
            "flash_free_beyond_file": max(0, FLASH_SIZE - file_size)}


def build(items: list[cmp.Loaded], *, runs: bool = True, min_run: int = 256) -> dict:
    """The map of each input, plus (two or more inputs) which partitions are identical to the first input's and the application run share."""
    maps = []
    for it in items:
        if it.image is None:
            raise MstarfwError(f"{it.label}: not an MStar image")
        ext = extents(it.image)
        maps.append({"label": it.label, "path": it.path, "size": it.size, "extents": ext, "totals": totals(ext, it.size)})
    out = {"images": maps, "identical": [], "application_runs": []}
    if len(items) < 2:
        return out
    pr = cmp.compare_partitions(items)
    base = items[0].label
    for row in pr["partitions"]:
        groups = row["identical_groups"]
        same = next((g for g in groups if base in g), [])
        out["identical"].append({"part": row["id"], "relation": row["relation"], "same_as_base": [l for l in same if l != base],
                                 "groups": groups})
    if runs:
        for it in items[1:]:
            m = cmp.shared_run_map(items[0], it, min_run)
            out["application_runs"].append({k: m[k] for k in ("a", "b", "a_size", "b_size", "min_run", "run_count", "shared_bytes",
                                                              "shared_fraction_of_a", "shared_fraction_of_b", "largest")})
    return out


def same_as_base(result: dict, part: str | None, label: str) -> str:
    """'=' marker text for one region of image `label` against the first image: 'identical', 'different', 'opaque' or ''."""
    if part is None or label == result["images"][0]["label"] or not result["identical"]:
        return ""
    row = next((r for r in result["identical"] if r["part"] == part), None)
    if row is None:
        return ""
    if row["relation"].startswith("opaque"):
        return "opaque (not compared)"
    return "identical" if label in row["same_as_base"] else "different"


# ---- sector view: per-4 KiB-sector facts for the interactive HTML map; counts only, no bytes leave this module ----
SECTOR = 4096
F_REFUSE, F_TRUST, F_SLOT2, F_CHANGED = 1, 2, 4, 8


def protected_ranges(data: bytes, size: int) -> list[dict]:
    """Protected ranges of one image, clipped to its size: the shared Dell write policy ('refuse') and the trust map
    (opaque partitions, signature tail, unchecked prefix). Each: start, end, source, label. Offsets only, never bytes."""
    from mstarfw.image import flashplan, trustmap

    out = [{"start": int(r["start"], 16), "end": int(r["end"], 16), "source": "layout-policy", "label": r["label"]} for r in flashplan.load_policy()["refuse"]]
    try:
        tm = trustmap.build(data)
    except Exception:  # noqa: BLE001 - not a Dell-shaped layout: policy ranges only
        return [r for r in out if r["start"] < size]
    for c in tm.checks:
        if c.state == "opaque":
            out += [{"start": lo, "end": hi, "source": "trust-map", "label": f"{c.id} ({c.title})"} for lo, hi in c.ranges]
        elif c.state == "unchecked" and c.kind == "unchecked-prefix":
            out += [{"start": lo, "end": hi, "source": "trust-map", "label": f"{c.id}: not checked by anyone"} for lo, hi in c.ranges]
    t = tm.tail
    if t.get("shape") == "hp-rsa2048":
        out.append({"start": t["signature"]["offset"], "end": t["key_block"]["offset"] + t["key_block"]["length"], "source": "trust-map", "label": "signature tail (HP RSA-2048)"})
    elif t.get("length"):
        out.append({"start": t["offset"], "end": t["offset"] + t["length"], "source": "trust-map", "label": f"signature tail ({t['shape']})"})
    return [{**r, "end": min(r["end"], size)} for r in out if r["start"] < size]


def second_slot(data: bytes) -> dict | None:
    """The second-slot pointer (descriptor word 6): {'armed': bool, 'start': offset or None}. The extent of the slot is [U]."""
    from mstarfw.image import layout

    lay = layout.scan(data)
    if lay.desc is None:
        return None
    return {"armed": bool(lay.desc[6]), "start": lay.desc[6] or None}


def _hit(sec: int, ranges: list[tuple[int, int]]) -> bool:
    return any(lo < sec + SECTOR and sec < hi for lo, hi in ranges)


def sectors(data: bytes, ext: list[dict], prot: list[dict], slot: dict | None) -> list[list]:
    """One row per 4 KiB sector: [extent index (largest overlap), percent non-0xFF, flags]."""
    pr = [(r["start"], r["end"]) for r in prot if r["source"] == "layout-policy"]
    tr = [(r["start"], r["end"]) for r in prot if r["source"] == "trust-map"]
    rows, ei = [], 0
    for a in range(0, len(data), SECTOR):
        chunk = data[a:a + SECTOR]
        while ei + 1 < len(ext) and ext[ei]["offset"] + ext[ei]["length"] <= a:
            ei += 1
        best, j = ei, ei
        while j < len(ext) and ext[j]["offset"] < a + SECTOR:
            if min(ext[j]["offset"] + ext[j]["length"], a + SECTOR) - max(ext[j]["offset"], a) > min(ext[best]["offset"] + ext[best]["length"], a + SECTOR) - max(ext[best]["offset"], a):
                best = j
            j += 1
        flags = (F_REFUSE if _hit(a, pr) else 0) | (F_TRUST if _hit(a, tr) else 0)
        if slot and slot["start"] is not None and a >= slot["start"] - slot["start"] % SECTOR and slot["armed"] and a < slot["start"] + SECTOR:
            flags |= F_SLOT2
        rows.append([best, round(100 * (len(chunk) - chunk.count(0xFF)) / len(chunk)), flags])
    return rows


def changed(base: bytes, other: bytes) -> list[int]:
    """Sector indexes where `other` differs from `base` (a short image counts as erased past its end)."""
    n = -(-max(len(base), len(other)) // SECTOR)
    pad = lambda d, a: d[a:a + SECTOR].ljust(SECTOR, b"\xff")  # noqa: E731
    return [i for i in range(n) if pad(base, i * SECTOR) != pad(other, i * SECTOR)]


def read_order(rows: list[list], prot_flags: int = F_REFUSE) -> list[dict]:
    """Programmer read-back order [I, own computation]: contiguous runs of non-erased sectors in ascending address, runs holding
    protected sectors (policy refuse) listed first because they can only be verified with an external programmer. Each run: order, start, end, sectors, class."""
    runs: list[dict] = []
    for i, (_, pct, fl) in enumerate(rows):
        if pct == 0:
            continue
        cls = "programmer-only" if fl & prot_flags else "usb"
        if runs and runs[-1]["end"] == i * SECTOR and runs[-1]["class"] == cls:
            runs[-1]["end"] += SECTOR
            runs[-1]["sectors"] += 1
        else:
            runs.append({"start": i * SECTOR, "end": i * SECTOR + SECTOR, "sectors": 1, "class": cls})
    runs.sort(key=lambda r: (r["class"] != "programmer-only", r["start"]))
    return [{"order": n + 1, **r} for n, r in enumerate(runs)]
