"""Structured resource diffs: strings per language, bitmaps by pixel, fonts by glyph."""

from __future__ import annotations

from mstarfw.codecs import resources
from mstarfw.codecs.resources import BitmapContainer, Font, StringContainer
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import fontformats as ff

from .compare_inputs import Loaded, _parts_of


def _bpp(fmt: int) -> int:
    return {1: 2, 2: 2, 3: 1, 4: 4}.get(fmt, 0)


def diff_strings(a: StringContainer, b: StringContainer, limit: int = 10) -> dict:
    out = {"kind": "strings", "languages": [len(a.languages), len(b.languages)], "per_language": []}
    for li in range(min(len(a.languages), len(b.languages))):
        sa, sb = a.languages[li], b.languages[li]
        n = min(len(sa), len(sb))
        changed = [i for i in range(n) if sa[i] != sb[i]]
        ex = []
        for i in changed[:limit]:
            try:
                ex.append({"id": i, "a": a.text(li, i)[:60], "b": b.text(li, i)[:60]})
            except (UnicodeDecodeError, IndexError):
                ex.append({"id": i, "a": sa[i].hex()[:40], "b": sb[i].hex()[:40]})
        out["per_language"].append({"language": li, "ids": [len(sa), len(sb)], "differing": len(changed),
                                    "only_a": max(0, len(sa) - n), "only_b": max(0, len(sb) - n), "examples": ex})
    out["identical"] = a.serialise() == b.serialise()
    return out


def diff_bitmaps(a: BitmapContainer, b: BitmapContainer, limit: int = 10) -> dict:
    n = min(len(a.bitmaps), len(b.bitmaps))
    diffs, same = [], 0
    for i in range(n):
        x, y = a.bitmaps[i], b.bitmaps[i]
        if (x.width, x.height) != (y.width, y.height):
            diffs.append({"index": i, "change": "size", "a": [x.width, x.height], "b": [y.width, y.height]})
            continue
        if x.fmt == y.fmt:
            bp = _bpp(x.fmt) or 1
            px = sum(1 for k in range(0, len(x.data), bp) if x.data[k : k + bp] != y.data[k : k + bp])
        else:
            try:
                ra, rb = x.pixels_rgba(), y.pixels_rgba()
                px = sum(1 for k in range(0, len(ra), 4) if ra[k : k + 4] != rb[k : k + 4])
            except MstarfwError:
                px = x.width * x.height
        if px:
            diffs.append({"index": i, "change": "pixels", "pixels": px, "total": x.width * x.height, "format": [x.fmt, y.fmt]})
        else:
            same += 1
    return {"kind": "bitmaps", "counts": [len(a.bitmaps), len(b.bitmaps)], "compared": n, "identical": same, "differing": len(diffs),
            "only_a": max(0, len(a.bitmaps) - n), "only_b": max(0, len(b.bitmaps) - n), "examples": diffs[:limit]}


def diff_resource(kind: str, da: bytes, db: bytes, limit: int = 10) -> dict:
    if kind == "mst-strings":
        return diff_strings(StringContainer.parse(da), StringContainer.parse(db), limit)
    if kind == "mst-bitmaps":
        return diff_bitmaps(BitmapContainer.parse(da), BitmapContainer.parse(db), limit)
    if kind == "tnof-font":
        d = ff.diff_fonts(Font.parse(da), Font.parse(db))
        d["differing"] = d["differing"][:limit] if len(d["differing"]) > limit else d["differing"]
        d["only_a"], d["only_b"] = d["only_a"][:limit], d["only_b"][:limit]
        return {"kind": "font", **d}
    raise MstarfwError(f"no structured diff for {kind}")


def compare_resources(items: list[Loaded], limit: int = 10) -> dict:
    """Structured diff of every resource container, input 0 against each later input."""
    base = items[0]
    out = {"base": base.label, "comparisons": []}
    if base.image is None:
        out["note"] = "first input is not an MStar image"
        return out
    bparts = _parts_of(base.image)
    for it in items[1:]:
        cmpd = {"label": it.label, "resources": []}
        if it.image is None:
            cmpd["note"] = "not an MStar image"
            out["comparisons"].append(cmpd)
            continue
        oparts = _parts_of(it.image)
        for pid, ca in bparts.items():
            kind = resources.detect(ca) if ca else None
            if not kind:
                continue
            cb = oparts.get(pid)
            if cb is None:
                cmpd["resources"].append({"part": pid, "kind": kind, "status": "missing in " + it.label})
            elif resources.detect(cb) != kind:
                cmpd["resources"].append({"part": pid, "kind": kind, "status": f"other is {resources.detect(cb)}"})
            elif ca == cb:
                cmpd["resources"].append({"part": pid, "kind": kind, "status": "identical", "size": len(ca)})
            else:
                try:
                    cmpd["resources"].append({"part": pid, "kind": kind, "status": "different", "diff": diff_resource(kind, ca, cb, limit)})
                except MstarfwError as e:
                    cmpd["resources"].append({"part": pid, "kind": kind, "status": "different", "diff_error": str(e)})
        for pid, cb in oparts.items():
            if pid not in bparts and cb and resources.detect(cb):
                cmpd["resources"].append({"part": pid, "kind": resources.detect(cb), "status": "missing in " + base.label})
        out["comparisons"].append(cmpd)
    return out


def render_resources(r: dict) -> str:
    lines = [f"base: {r['base']}"]
    if r.get("note"):
        lines.append(r["note"])
    for c in r["comparisons"]:
        lines.append(f"vs {c['label']}" + (f": {c['note']}" if c.get("note") else ""))
        for x in c.get("resources", []):
            lines.append(f"  {x['part']} {x['kind']}: {x['status']}")
            d = x.get("diff")
            if not d:
                if x.get("diff_error"):
                    lines.append(f"      {x['diff_error']}")
                continue
            if d["kind"] == "strings":
                lines.append(f"      languages {d['languages']}")
                for pl in d["per_language"]:
                    if pl["differing"] or pl["only_a"] or pl["only_b"]:
                        lines.append(f"      lang {pl['language']}: {pl['differing']} of {pl['ids']} ids differ, only-a {pl['only_a']}, only-b {pl['only_b']}")
                        for e in pl["examples"][:3]:
                            lines.append(f"        id {e['id']}: {e['a']!r} -> {e['b']!r}")
            elif d["kind"] == "bitmaps":
                lines.append(f"      bitmaps {d['counts']}: {d['identical']} identical, {d['differing']} differ, only-a {d['only_a']}, only-b {d['only_b']}")
                for e in d["examples"][:5]:
                    lines.append(f"        #{e['index']} {e['change']}: " + (f"{e['pixels']}/{e['total']} px" if e["change"] == "pixels" else f"{e['a']} -> {e['b']}"))
            else:
                lines.append(f"      font cells {d['a']['size']} vs {d['b']['size']}, {d['shared']} shared codes, only-a {len(d['only_a'])}, only-b {len(d['only_b'])}, "
                             + (f"{len(d['differing'])} shared glyphs differ (list capped)" if d["comparable"] else "cells differ: pixels not compared"))
    return "\n".join(lines)
