"""`mstarfw compare report A B`: the whole comparison of two firmware images as one report (text, md or self-contained html).

Built from the existing comparison machinery (`image.compare*`, `formats.tables`, `image.regions`), never from its own
scans, so every number agrees with `compare summary`, `compare partitions`, `compare resources` and `compare runs`.
Opaque partitions (0109, 0817, 0827, d000) appear by stored length only. Read only; the output is a NEW file or stdout.
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.commands.compare import compare_app, show_left_out, summary_report
from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import tables as T
from mstarfw.image import compare as cmp
from mstarfw.image import regions
from mstarfw.matrix.functions import load_index
from mstarfw.report import Report, Table

SECURE = {"0109", "010f"}  # Secure R2 firmware: sizes and relation only, no byte-level diff counts
BIG = 1_000_000  # "no cap" for example lists, so counts are exact


def _partition_rows(items: list[cmp.Loaded], pr: dict) -> tuple[list[list], dict]:
    a, b = (cmp._parts_of(i.image) for i in items)
    rows, changed = [], 0
    for row in pr["partitions"]:
        ea, eb = row["entries"]
        size = [e["size"] if "size" in e else (f"{e['stored_length']}*" if e.get("present") else "-") for e in (ea, eb)]
        diff = ""
        ca, cb = a.get(row["id"]), b.get(row["id"])
        if row["relation"] == "different" and ca is not None and cb is not None and row["id"] not in SECURE:
            diff = sum(x != y for x, y in zip(ca, cb)) + abs(len(ca) - len(cb)) if len(ca) == len(cb) else f"size differs by {abs(len(ca) - len(cb))}"
            changed += 1
        rows.append([row["id"], row["relation"], size[0], size[1], diff, ea.get("resource") or eb.get("resource") or ""])
    return rows, {"different": changed}


def _resource_sections(rep: Report, rr: dict) -> dict:
    comp = rr["comparisons"][0] if rr["comparisons"] else {"resources": []}
    over, strs, fonts, bmps = [], [], [], []
    for x in comp.get("resources", []):
        d = x.get("diff")
        over.append([x["part"], x["kind"], x["status"], x.get("diff_error", "")])
        if not d:
            continue
        if d["kind"] == "strings":
            for pl in d["per_language"]:
                strs.append([x["part"], pl["language"], f"{pl['ids'][0]} / {pl['ids'][1]}", pl["differing"], pl["only_a"], pl["only_b"]])
        elif d["kind"] == "bitmaps":
            bmps.append([x["part"], f"{d['counts'][0]} / {d['counts'][1]}", d["identical"], d["differing"], d["only_a"], d["only_b"]])
        else:
            fonts.append([x["part"], f"{d['a']['size']} / {d['b']['size']}", d["shared"], len(d["differing"]) if d["comparable"] else "cells differ",
                          len(d["only_a"]), len(d["only_b"])])
    rep.section("Resource containers").tables.append(Table(["partition", "kind", "status", "note"], over))
    if strs:
        rep.section("Strings (per language)").tables.append(Table(["partition", "language", "ids A / B", "differing", "only in A", "only in B"], strs))
    if fonts:
        rep.section("Fonts").tables.append(Table(["partition", "cell size A / B", "shared codes", "differing glyphs", "only in A", "only in B"], fonts))
    if bmps:
        rep.section("Bitmaps").tables.append(Table(["partition", "count A / B", "identical", "differing", "only in A", "only in B"], bmps))
    return {"containers": len(over), "identical": sum(1 for r in over if r[2] == "identical")}


def _tables_section(rep: Report, items: list[cmp.Loaded]) -> dict:
    sets = [T.find_tables(i.image.app_content, containers.app_base(i.image.desc)) for i in items]
    c = T.compare_sets(*sets)
    rows = [[d.id, d.status, f"{d.max_error:.4g}", f"{d.mean_error:.4g}", d.note] for d in c.both if d.status != "identical"]
    sec = rep.section("Picture-mode tables")
    sec.tables.append(Table(["table", "status", "max error", "mean error", "note"], rows))
    counts = {k: sum(d.status == k for d in c.both) for k in ("identical", "scaled", "different", "shape-differs")}
    sec.text = (f"{len(c.both)} tables in both ({', '.join(f'{v} {k}' for k, v in counts.items())}); only in A: {len(c.only_a)}, only in B: {len(c.only_b)}; the table lists the ones that are not identical")
    return {"both": len(c.both), **counts, "only_a": len(c.only_a), "only_b": len(c.only_b)}


def _regions_section(rep: Report, items: list[cmp.Loaded], min_run: int, limit: int) -> tuple[dict, dict]:
    m = cmp.shared_run_map(items[0], items[1], min_run)
    ch = regions.changed_regions(m["runs"], m["a_size"])
    changed = sum(r["length"] for r in ch)
    sec = rep.section("Application: shared runs and changed regions",
                      f"Application of {m['a']} ({m['a_size']:,} B inflated) against {m['b']} ({m['b_size']:,} B); runs of at least {min_run} B. "
                      f"{m['run_count']} shared runs, {m['shared_bytes']:,} B = {m['shared_fraction_of_a']:.1%} of A and {m['shared_fraction_of_b']:.1%} of B; "
                      f"{len(ch)} changed regions of A, {changed:,} B ({changed / m['a_size']:.1%}).")
    sec.tables.append(Table(["rank", "A offset", "length", "B offset"], [[i + 1, f"{r['a_offset']:#x}", f"{r['length']:,}", f"{r['b_offset']:#x}"]
                                                                          for i, r in enumerate(sorted(m["runs"], key=lambda r: -r["length"])[:limit])],
                            f"largest {min(limit, m['run_count'])} shared runs"))
    sec.tables.append(Table(["rank", "A offset", "length"], [[i + 1, f"{r['offset']:#x}", f"{r['length']:,}"]
                                                              for i, r in enumerate(sorted(ch, key=lambda r: -r["length"])[:limit])],
                            f"largest {min(limit, len(ch))} changed regions of A"))
    return m, {"min_run": min_run, "run_count": m["run_count"], "shared_bytes": m["shared_bytes"], "changed_regions": len(ch), "changed_bytes": changed}


def _function_section(rep: Report, m: dict, index: Path, base: int, limit: int) -> dict:
    ov = regions.function_overlap(load_index(index, base), m["runs"], m["a_size"])
    c = ov["counts"]
    sec = rep.section("Function index overlap",
                      f"{ov['considered']} indexed functions (thunks and functions under 24 B dropped; {ov['skipped']} outside A) against the shared runs of A: "
                      f"{c['shared']} fully shared, {c['partial']} partly, {c['changed']} not at all. Offsets assume the index labels A (label = offset + {base:#x}) [I].")
    sec.tables.append(Table(["subsystem", "shared", "partial", "changed"], [[k, v["shared"], v["partial"], v["changed"]] for k, v in sorted(ov["by_subsystem"].items())]))
    worst = sorted((r for r in ov["rows"] if r["status"] != "shared"), key=lambda r: -(r["size"] - r["covered"]))[:limit]
    sec.tables.append(Table(["function", "offset", "size", "covered", "status"], [[r["name"], f"{r['offset']:#x}", r["size"], r["covered"], r["status"]] for r in worst],
                            f"{len(worst)} functions with the most uncovered bytes"))
    return {"considered": ov["considered"], **c}


def build_report(items: list[cmp.Loaded], files: list[Path], *, min_run: int = 256, limit: int = 15, index: Path | None = None,
                 index_base: int | None = None) -> Report:
    if len(items) != 2 or any(i.image is None for i in items):
        raise MstarfwError("compare report needs exactly two MStar images")
    s = cmp.identity_summary(items)
    summ = summary_report(s, files)
    a, b = items[0].label, items[1].label
    rep = Report("compare report", f"firmware comparison: {a} vs {b}", subject=", ".join(str(f) for f in files), data={"summary": s})
    rep.findings += summ.findings
    rep.sections += summ.sections  # "Images": the very table `compare summary` prints
    rep.notes += summ.notes
    pr = cmp.compare_partitions(items)
    rows, pdata = _partition_rows(items, pr)
    sec = rep.section("Partitions", "sizes are inflated content bytes; * = opaque partition (stored length only, never compared); differing = bytes that differ when the sizes match")
    sec.tables.append(Table(["partition", "relation", f"size {a}", f"size {b}", "differing", "resource"], rows))
    rep.data["partitions"] = {"rows": len(rows), **pdata, "relations": {r["id"]: r["relation"] for r in pr["partitions"]}}
    rep.data["resources"] = _resource_sections(rep, cmp.compare_resources(items, BIG))
    rep.data["tables"] = _tables_section(rep, items)
    m, rep.data["regions"] = _regions_section(rep, items, min_run, limit)
    if index is not None:
        own = containers.app_base(items[0].image.desc) - containers.PREFIX_LENGTH
        rep.data["function_index"] = _function_section(rep, m, index, own if index_base is None else index_base, limit)
    rep.notes.append("evidence: sizes, hashes and diffs are [C] (computed from the files); the function index overlap is [I] (index labels assumed to match A)")
    return rep


@compare_app.command("report")
def report_cmd(a: Path = typer.Argument(..., help="first firmware (the base: offsets are A's)"), b: Path = typer.Argument(..., help="second firmware"),
               label: list[str] = typer.Option(None, "--label", help="short name for each file, in order; repeat"),
               member: str = typer.Option(None, "--member", help="ZIP member to use"),
               fmt: str = typer.Option("html", "--format", help="html, md (or text, json)"),
               min_run: int = typer.Option(256, "--min-run", help="shortest shared run in bytes (>= 95)"),
               limit: int = typer.Option(15, help="rows per long table"),
               index: Path = typer.Option(None, "--index", help="function index TSV (address, size, name, subsystem): adds the function overlap section; off by default"),
               index_base: str = typer.Option(None, "--index-base", help="index label = application offset of A + this (decimal or 0x hex; default: what file A says)"),
               as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Render the comparison of A against B (partitions, tables, strings, fonts, bitmaps, shared runs and changed regions) as html or md.

    Access: reads files; writes the report only with --out.
    """
    with handled(as_json or fmt == "json"):
        items = cmp.load_inputs([a, b], label or None, member)
        rep = build_report(items, [a, b], min_run=min_run, limit=limit, index=index, index_base=None if index_base is None else int(index_base, 0))
        show_left_out(rep, items)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    """The `report` command is attached to the `compare` group at import; nothing else to add."""
