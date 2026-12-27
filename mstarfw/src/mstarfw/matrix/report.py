"""The comparison matrix: runs every comparison over a set of firmware files and renders one Markdown document.

`build` returns plain dicts (JSON-ready); `render_markdown` turns them into the report. Sections are independent
and can be skipped (`skip`) because the application run matrix and the function match take tens of seconds.
Which comparisons mean something is stated in `MEANINGFUL` and printed in the report.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from pathlib import Path

from mstarfw.core import containers
from mstarfw.image import facts as facts_mod, identify as ident_mod
from mstarfw.formats import tables as T
from mstarfw.codecs import resources
from mstarfw.matrix import functions as F, runs, strings as S, vcp

SECTIONS = ("identity", "timeline", "partitions", "runs", "pm", "functions", "strings", "vcp", "menu", "tables", "fonts")
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}

MEANINGFUL = [
    ("identity, timeline, partition set", "yes", "Read from fixed fields and build strings; cheap and exact. A date is a build stamp, not a release date [I]."),
    ("application shared runs", "yes, with care", "Exact bytes shared in runs of 256 B or more. High between builds of one code line (KTC and Cooler Master), "
     "lower across SDK generations. Shifted runs show code that moved; a low value does not mean different behaviour."),
    ("8051 PM code (shingles)", "partly", "Exact 32-byte windows. Small local edits and rebuilt addresses break windows, so this undercounts similarity [I]."),
    ("function similarity (Dell index)", "yes, for Dell-derived questions", "Answers 'is the Dell function X present here'. It does not name functions that exist "
     "only in the other firmware, and a vote-based match can be fooled by shared library code [I]."),
    ("string sets and feature words", "yes, as a hint", "Shows what the SDK build carries (DSC, HDMI 2.1, PCHDR, USB), not what the product enables. Debug text may be "
     "compiled in but unused."),
    ("DDC/CI capability codes", "yes", "What each firmware advertises. Advertised is not handled and handled is not always advertised; see handler presence."),
    ("picture tables", "yes", "Identical tables mean the same factory defaults or SDK constants. Only meaningful for ids the catalogue knows."),
    ("fonts", "yes", "Cell size, depth and code coverage decide what text can be drawn. Font bitmaps are not compared across different cell sizes."),
    ("whole-file hash or byte diff", "no", "Containers differ in size, signatures and fill; compare the parts instead."),
    ("OSD menu text across vendors", "KTC, GP27U", "Per-language blobs in the application, decoded by `menutext` (Latin, Cyrillic, Vietnamese, Turkish and CJK glyph strings). Dough uses the same record layout with another code alphabet [U]; the Dell and LG use the flash string container."),
]


def _stamp(s: str | None) -> date | None:
    m = re.match(r"([A-Z][a-z]{2}) +(\d{1,2}) (\d{4})", s or "")
    return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2))) if m and m.group(1) in MONTHS else None


def _app(path: Path) -> bytes:
    return containers.parse_image(ident_mod.read_firmware(path)).app_content


def _font_info(img: containers.Image) -> dict:
    out = {}
    for pid, p in img.partitions.items():
        if p.content and resources.detect(p.content) == "tnof-font":
            f = resources.Font.parse(p.content)
            codes = [c for a, b, _ in f.blocks for c in range(a, b + 1)]
            out[f"{pid:04x}"] = {"cell": f"{f.width}x{f.height}", "bpp": f.bpp, "glyphs": len(f.glyphs) if hasattr(f, "glyphs") else len(codes),
                                 "latin": sum(0x20 <= c <= 0x24F for c in codes), "cjk": sum(0x3000 <= c <= 0x9FFF or 0xFF00 <= c <= 0xFFEF for c in codes),
                                 "other": sum(not (0x20 <= c <= 0x24F or 0x3000 <= c <= 0x9FFF or 0xFF00 <= c <= 0xFFEF) for c in codes),
                                 "codes_sha": _sha(bytes(str(codes), "ascii"))}
    return out


def _sha(b: bytes) -> str:
    import hashlib

    return hashlib.sha256(b).hexdigest()[:12]


def build(files: dict[str, Path], index: Path | None = None, skip: set[str] | None = None, reference: str | None = None,
          min_run: int = 256) -> dict:
    """Run the comparisons. `files` maps label to path; `reference` (default: first label) is the Dell for function matching."""
    skip = skip or set()
    labels = list(files)
    ref = reference or labels[0]
    datas = {lab: ident_mod.read_firmware(p) for lab, p in files.items()}
    imgs = {lab: containers.parse_image(d) for lab, d in datas.items()}
    apps = {lab: im.app_content for lab, im in imgs.items()}
    bases = {lab: containers.app_base(im.desc) for lab, im in imgs.items()}
    res: dict = {"labels": labels, "reference": ref, "skipped": sorted(skip)}
    if "identity" not in skip:
        res["identity"] = {lab: facts_mod.gather(files[lab], lab).as_dict() for lab in labels}
    if "timeline" not in skip:
        ev = []
        for lab in labels:
            f = res["identity"][lab] if "identity" in res else facts_mod.gather(files[lab], lab).as_dict()
            if f["sdk_build"]:
                ev.append({"label": lab, "what": "boot loader compile stamp", "text": f["sdk_build"], "date": str(_stamp(f["sdk_build"]))})
            for n, b in enumerate(f["pm_builds"]):
                if b:
                    ev.append({"label": lab, "what": f"8051 PM bank {n + 1} compile stamp", "text": b, "date": str(_stamp(b))})
            if f["factory_date"]:
                d8 = f["factory_date"]
                ev.append({"label": lab, "what": "factory date string in the application", "text": d8, "date": f"{d8[:4]}-{d8[4:6]}-{d8[6:]}"})
            if f["fw_version"]:
                ev.append({"label": lab, "what": "FW string", "text": f["fw_version"], "date": None})
        res["timeline"] = sorted(ev, key=lambda e: (e["date"] or "9999", e["label"]))
    if "partitions" not in skip:
        ids = sorted({f"{p:04x}" for im in imgs.values() for p in im.partitions})
        res["partitions"] = {"ids": ids, "present": {lab: [i for i in ids if int(i, 16) in imgs[lab].partitions] for lab in labels}}
    if "runs" not in skip:
        res["runs"] = runs.app_matrix(apps, min_run)
    if "pm" not in skip:
        res["pm"] = runs.pm_matrix(datas)
    rows_by = {}
    if "functions" not in skip and index is not None:
        fns = F.load_index(index, bases[ref] - containers.PREFIX_LENGTH)
        rows_by = {lab: F.match_functions(apps[ref], fns, apps[lab]) for lab in labels if lab != ref}
        res["functions"] = {"reference": ref, "index": str(index), "per_firmware": {
            lab: {**F.coverage(rows), "new_regions": F.new_regions(rows, len(apps[lab]))} for lab, rows in rows_by.items()}}
    if "strings" not in skip:
        sets = {lab: S.ascii_strings(app) for lab, app in apps.items()}
        res["strings"] = {"counts": {lab: len(s) for lab, s in sets.items()}, "features": S.feature_matrix(sets),
                          "pairs": {f"{a}|{b}": S.diff_sets(sets[a], sets[b]) for i, a in enumerate(labels) for b in labels[i + 1 :]},
                          "only_in_each_vs_ref": {lab: S.only_in(sets[lab], sets[ref], 25, r"HDR|DSC|HDMI|USB|FRL|UHBR|VRR|PCHDR|eDP|Dolby|HLG")
                                                  for lab in labels if lab != ref}}
    if "vcp" not in skip:
        res["vcp"] = vcp.code_matrix(apps)
        if rows_by:
            res["vcp"]["handlers"] = vcp.handler_presence(rows_by)
        res["vcp"]["vendor_tables"] = vcp.vendor_tables(apps, bases)
    if "menu" not in skip:
        from mstarfw.formats import menutext

        menu = {}
        for lab, app in apps.items():
            d = menutext.decode_tables(app, bases[lab])
            menu[lab] = {"tables": len(d["tables"]), "glyphs": d["glyph_count"], "decoded": d["decoded"], "languages": menutext.language_set(d) if d["decoded"] else {},
                         "positions": max((len(t["languages"]) for t in d["tables"]), default=0)}
        res["menu"] = menu
    if "tables" not in skip:
        sets_t = {lab: T.find_tables(app, bases[lab]) for lab, app in apps.items()}
        out = {"found": {lab: len(ts.tables) for lab, ts in sets_t.items()}, "vs_reference": {}}
        for lab in labels:
            if lab == ref:
                continue
            c = T.compare_sets(sets_t[ref], sets_t[lab])
            cnt = Counter(d.status for d in c.both)
            out["vs_reference"][lab] = {"common": len(c.both), "status": dict(cnt),
                                        "different": [d.id for d in c.both if d.status != "identical"], "only_reference": len(c.only_a), "only_other": c.only_b}
        res["tables"] = out
    if "fonts" not in skip:
        res["fonts"] = {lab: _font_info(imgs[lab]) for lab in labels}
    return res


def _row(cells: list) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _table(head: list[str], rows: list[list]) -> list[str]:
    return [_row(head), _row(["---"] * len(head)), *[_row(r) for r in rows], ""]


def render_markdown(r: dict) -> str:
    L = r["labels"]
    out = ["# Firmware comparison matrix", "", f"Firmwares: {', '.join(L)}. Reference for function matching: {r['reference']}. "
           "Tags: [C] confirmed in bytes, [I] inferred, [U] unknown. Generated by `mstarfw matrix`; offline, read only.", ""]
    if "identity" in r:
        out += ["## Identity", ""]
        rows = []
        for k, title in (("kind", "image kind"), ("size", "file size"), ("soc", "SoC (boot string)"), ("sdk_build", "boot compile stamp"),
                         ("pm_builds", "PM compile stamps"), ("fw_version", "FW string"), ("factory_date", "factory date"), ("sda", "SDA job"), ("panel", "panel strings"),
                         ("ddc_family", "DDC capability family"), ("ddc_model", "DDC model()"), ("app_inflated", "application inflated")):
            rows.append([title] + [r["identity"][lab][k] if r["identity"][lab][k] not in (None, [], "") else "-" for lab in L])
        def _edids(lab):
            c = Counter()
            for e in r["identity"][lab]["edids"]:
                c[e["name"] or e["manufacturer"]] += e["count"]
            return ", ".join(f"{n} x{k}" for n, k in c.items()) or "-"

        rows.append(["EDID models (application)"] + [_edids(lab) for lab in L])
        rows.append(["PM layout"] + [", ".join(f"{b['code_start']:#x}-{b['code_end']:#x}" for b in r["identity"][lab]["pm_layout"]) for lab in L])
        out += _table(["field"] + L, rows)
    if "timeline" in r:
        out += ["## Version timeline", ""] + _table(["date", "firmware", "what", "text"],
                                                    [[e["date"] or "-", e["label"], e["what"], e["text"]] for e in r["timeline"]])
    if "partitions" in r:
        out += ["## Partition sets", ""] + _table(["partition"] + L, [[i] + ["x" if i in r["partitions"]["present"][lab] else "" for lab in L] for i in r["partitions"]["ids"]])
    if "runs" in r:
        m = r["runs"]
        out += [f"## Application shared runs (>= {m['min_run']} B)", "",
                "Cell: shared bytes as a share of the row firmware's application / of the column firmware's; then the share of shared bytes that sit at a different offset (shifted).", ""]
        rows = []
        for a in L:
            cells = [a]
            for b in L:
                if a == b:
                    cells.append("-")
                    continue
                p = m["pairs"].get(f"{a}|{b}") or m["pairs"].get(f"{b}|{a}")
                swap = f"{b}|{a}" in m["pairs"]
                x, y = (p["of_b"], p["of_a"]) if swap else (p["of_a"], p["of_b"])
                cells.append(f"{x:.1%} / {y:.1%}; shifted {p['shifted_fraction_of_shared']:.0%}")
            rows.append(cells)
        out += _table(["app"] + L, rows)
    if "pm" in r:
        out += ["## 8051 PM code (32-byte exact windows)", ""] + _table(
            ["pair", "bank", "bytes a", "bytes b", "a covered"],
            [[k.split("|")[0] + " vs " + k.split("|")[1], k.split("|")[2], v["a_bytes"], v["b_bytes"], f"{v['of_a']:.1%}"] for k, v in r["pm"]["pairs"].items()])
    if "functions" in r:
        f = r["functions"]
        out += [f"## Function similarity (Dell index `{Path(f['index']).name}` matched into each firmware)", ""]
        out += _table(["firmware", "functions matched", "bytes matched", "of Dell function bytes"],
                      [[lab, f"{v['matched']} / {v['functions']}", f"{v['matched_bytes']:,}", f"{v['matched_fraction_bytes']:.1%}"] for lab, v in f["per_firmware"].items()])
        subs = sorted({s for v in f["per_firmware"].values() for s in v["by_subsystem"]})
        out += _table(["subsystem (matched/total)"] + list(f["per_firmware"]),
                      [[s] + [f"{v['by_subsystem'].get(s, {}).get('matched', 0)}/{v['by_subsystem'].get(s, {}).get('functions', 0)}" for v in f["per_firmware"].values()] for s in subs])
        for lab, v in f["per_firmware"].items():
            out += [f"Largest Dell functions with no match in {lab}: " + ", ".join(f"{u['name']} ({u['size']} B, {u['subsystem']})" for u in v["largest_unmatched"][:6]),
                    f"Largest stretches of {lab} not covered by any matched Dell function: " + ", ".join(f"{g['offset']:#x}+{g['length']:,}" for g in v["new_regions"][:6]), ""]
    if "strings" in r:
        s = r["strings"]
        out += ["## Text sets", "", "Distinct printable strings (>= 6 characters) in each application: " + ", ".join(f"{k} {v:,}" for k, v in s["counts"].items()), ""]
        out += _table(["feature words (distinct strings)"] + L, [[k] + [v[lab] for lab in L] for k, v in s["features"].items()])
        out += _table(["pair", "only in first", "only in second", "common", "Jaccard"],
                      [[k.replace("|", " vs "), v["only_a"], v["only_b"], v["common"], v["jaccard"]] for k, v in s["pairs"].items()])
        for lab, lst in s["only_in_each_vs_ref"].items():
            out += [f"Feature strings in {lab} but not in {r['reference']} (longest first):", ""] + [f"- `{x[:100]}`" for x in lst[:12]] + [""]
    if "vcp" in r:
        v = r["vcp"]
        out += ["## DDC/CI VCP codes advertised", "", "Capability family word: " + ", ".join(f"{k}={x}" for k, x in v["family"].items()), ""]
        out += _table(["code"] + L, [[c] + ["x" if p[lab] else "" for lab in L] for c, p in v["codes"].items()])
        if "handlers" in v:
            out += ["Dell vendor and DDC handler functions matched into each firmware (yes = matched, weak = a few windows agree, no = none; the number is the share of sampled windows that agree). A `no` does not prove the code is absent: the SDK's own routines relocate and rarely match exactly [I].", ""]
            out += _table(["function"] + [lab for lab in L if lab != r["reference"]],
                          [[n] + [(("yes " if h[lab]["matched"] else "weak " if h[lab].get("weak") else "no ") + f"{h[lab]['similarity']:.2f}") if h.get(lab) else "-" for lab in L if lab != r["reference"]] for n, h in v["handlers"].items()])
    if "menu" in r:
        out += ["## User-menu text (application language tables)", "",
                "Tables of per-language blobs (`mstarfw app-strings menu`); the label is the guessed language of each blob [I]. A firmware with none keeps its menu text in a flash string container or an alphabet not decoded here.", ""]
        out += _table(["firmware", "language tables", "language positions", "glyph store", "entries by language"],
                      [[lab, m["tables"], m["positions"], m["glyphs"] or "-", ", ".join(f"{k} {v}" for k, v in m["languages"].items()) or ("record chains found, alphabet not decoded [U]" if m["tables"] else "-")] for lab, m in r["menu"].items()])
    if "vendor_tables" in r.get("vcp", {}):
        vt = r["vcp"]["vendor_tables"]
        out += ["DDC/CI vendor sub-command jump tables found in the bytes (opcodes F0, F1 and CC lead to them; `slot 0x30` is the table slot of sub-command 0x30 for the MStar table) [C for the tables, I for the sub-command meaning]:", ""]
        rows = []
        for lab in L:
            rep = vt["per_firmware"][lab]
            m, d = rep["mstar"], rep["dell"]
            rows.append([lab, f"{m['table_at']:#x} ({m['handlers']} sub-commands)" if m else "none", f"{d['table_at']:#x} ({d['handlers']} handlers)" if d else "none"])
        out += _table(["firmware", "MStar vendor table", "Dell sub-code table"], rows)
        out += [f"Sub-commands in both sets: {', '.join(f'{x:#04x}' for x in vt['sets']['both'])}.", ""]
    if "tables" in r:
        t = r["tables"]
        out += ["## Picture tables against the reference", "", "Tables found: " + ", ".join(f"{k} {v}" for k, v in t["found"].items()), ""]
        out += _table(["firmware", "in both", "status", "not identical", "only in other"],
                      [[lab, v["common"], ", ".join(f"{k} {n}" for k, n in v["status"].items()), ", ".join(v["different"]) or "-", ", ".join(v["only_other"]) or "-"] for lab, v in t["vs_reference"].items()])
    if "fonts" in r:
        out += ["## Fonts", ""]
        rows = []
        for lab in L:
            for pid, f in r["fonts"][lab].items():
                rows.append([lab, pid, f["cell"], f"{f['bpp']} bpp", f["glyphs"], f["latin"], f["cjk"], f["other"], f["codes_sha"]])
        out += _table(["firmware", "partition", "cell", "depth", "glyphs", "latin", "CJK", "other", "code-set id"], rows)
    out += ["## Which comparisons mean something", ""] + _table(["comparison", "meaningful", "why"], [list(x) for x in MEANINGFUL])
    return "\n".join(out)
