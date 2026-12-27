"""Shared byte runs between applications, and the identity summary."""

from __future__ import annotations

from mstarfw.codecs import resources
from mstarfw.core import bulkcore, containers
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256

from .compare_inputs import APP, Loaded, _parts_of


SEED = 64
STRIDE = 32


def shared_runs(a: bytes, b: bytes, min_run: int = 256) -> list[dict]:
    """Maximal byte runs of `a` (length >= min_run) found in `b`, in order of position in `a`.

    Method: `b` is indexed by 64-byte seeds at 32-byte-aligned offsets, so every shared run of 95 bytes or more holds
    an indexed seed. Scanning `a` left to right, a seed hit is extended both ways (back only to the end of the previous
    run); the longest extension among the candidates wins. A run of `a` that occurs several times in `b` is reported
    once, with its first (lowest) offset in `b`. Positions are offsets into the given byte strings.
    """
    if min_run < SEED + STRIDE - 1:
        raise MstarfwError(f"min_run must be at least {SEED + STRIDE - 1}")
    core = bulkcore.native()
    if core is not None and isinstance(a, bytes) and isinstance(b, bytes):
        return [{"a_offset": ao, "b_offset": bo, "length": n} for ao, bo, n in core.bulk_shared_runs(a, b, min_run)]
    index: dict[bytes, list[int]] = {}
    for q in range(0, len(b) - SEED + 1, STRIDE):
        index.setdefault(b[q : q + SEED], []).append(q)
    runs, p, floor = [], 0, 0
    last = len(a) - SEED
    while p <= last:
        cands = index.get(a[p : p + SEED])
        if not cands:
            p += 1
            continue
        best = None
        for q in cands:
            s = 0
            while p - s - 1 >= floor and q - s - 1 >= 0 and a[p - s - 1] == b[q - s - 1]:
                s += 1
            e = SEED
            while p + e < len(a) and q + e < len(b) and a[p + e] == b[q + e]:
                e += 1
            if best is None or s + e > best[0] or (s + e == best[0] and q - s < best[2]):
                best = (s + e, p - s, q - s)
        length, ao, bo = best
        if length >= min_run:
            runs.append({"a_offset": ao, "b_offset": bo, "length": length})
        floor = ao + length
        p = floor if floor > p else p + 1
    return runs


def shared_run_map(a: Loaded, b: Loaded, min_run: int = 256, part: str = APP) -> dict:
    if a.image is None or b.image is None:
        raise MstarfwError("shared runs need two MStar images")
    pa, pb = _parts_of(a.image).get(part), _parts_of(b.image).get(part)
    if pa is None or pb is None:
        raise MstarfwError(f"partition {part} is not comparable in both inputs")
    runs = shared_runs(pa, pb, min_run)
    total = sum(r["length"] for r in runs)
    return {"a": a.label, "b": b.label, "part": part, "a_size": len(pa), "b_size": len(pb), "min_run": min_run,
            "run_count": len(runs), "shared_bytes": total, "shared_fraction_of_a": round(total / len(pa), 4) if pa else 0.0,
            "shared_fraction_of_b": round(total / len(pb), 4) if pb else 0.0,
            "largest": max(runs, key=lambda r: r["length"]) if runs else None, "runs": runs}


def render_runs(m: dict, limit: int = 25) -> str:
    lines = [f"{m['part']}: a={m['a']} ({m['a_size']} B) vs b={m['b']} ({m['b_size']} B), runs >= {m['min_run']} B",
             f"{m['run_count']} runs, {m['shared_bytes']:,} B shared = {m['shared_fraction_of_a']:.1%} of a, {m['shared_fraction_of_b']:.1%} of b",
             f"{'a offset':>10} {'b offset':>10} {'length':>9}"]
    for r in sorted(m["runs"], key=lambda r: -r["length"])[:limit]:
        lines.append(f"{r['a_offset']:#10x} {r['b_offset']:#10x} {r['length']:>9,}")
    if m["run_count"] > limit:
        lines.append(f"... {m['run_count'] - limit} more (use --limit or --json)")
    return "\n".join(lines)


# ---- identity summary ----------------------------------------------------------------------------------------


def _build_strings(app: bytes) -> list[str]:
    """Printable strings in the application that look like a build stamp (YYYYMMDD or vN.N.N); a hint, not a parse [U]."""
    import re

    found = []
    for m in re.finditer(rb"(?:20[12]\d[01]\d[0-3]\d|[Vv]\d{1,3}\.\d{1,3}(?:\.\d{1,3})?)(?![\d.])", app):
        s = m.group().decode()
        if s not in found:
            found.append(s)
        if len(found) >= 6:
            break
    return found


def identity_summary(items: list[Loaded]) -> dict:
    rows, by_file, by_app = [], {}, {}
    for it in items:
        r = {"label": it.label, "path": it.path, "size": it.size, "sha256": it.file_sha256}
        if it.image is None:
            r["kind"] = "not an MStar image (fingerprint only, not parsed)"
        else:
            im = it.image
            d = containers.describe(im)
            r.update(kind="mstar-image", descriptor_at=im.descriptor_at, prefix=im.prefix, image_end=im.end,
                     checks=im.checks, checks_ok=all(im.checks.values()) if im.checks else None,
                     app={"inflated": len(im.app_content), "sha256": sha256(im.app_content)},
                     partitions=len(d["partitions"]),
                     partition_hashes={k: sha256(c) for k, c in _parts_of(im).items() if k != APP and c is not None and not resources.detect(c)},
                     resources=sorted({f"{pid}:{resources.detect(c)}" for pid, c in _parts_of(im).items() if c and resources.detect(c)}),
                     stamp_hints=_build_strings(im.app_content))
            by_app.setdefault(r["app"]["sha256"], []).append(it.label)
        by_file.setdefault(it.file_sha256, []).append(it.label)
        rows.append(r)
    return {"images": rows, "identical_files": [v for v in by_file.values() if len(v) > 1],
            "identical_applications": [v for v in by_app.values() if len(v) > 1]}


def render_summary(s: dict) -> str:
    lines = [f"{'label':<28} {'size':>9} {'app inflated':>12} {'app sha256':<14} {'parts':>5} checks  resources"]
    for r in s["images"]:
        if r["kind"] != "mstar-image":
            lines.append(f"{r['label']:<28} {r['size']:>9} {'-':>12} {r['sha256'][:12]:<14} {'-':>5} -       {r['kind']}")
            continue
        ok = {True: "ok", False: "FAIL", None: "-"}[r["checks_ok"]]
        lines.append(f"{r['label']:<28} {r['size']:>9} {r['app']['inflated']:>12} {r['app']['sha256'][:12]:<14} {r['partitions']:>5} {ok:<7} "
                     f"{len(r['resources'])} containers; stamp hints {', '.join(r['stamp_hints']) or 'none'}")
    for key, title in (("identical_files", "identical files"), ("identical_applications", "identical applications")):
        for g in s[key]:
            lines.append(f"{title}: {', '.join(g)}")
    lines.append("stamp hints are regex matches in the application (dates, vN.N); hints only, not a parsed version field")
    return "\n".join(lines)
