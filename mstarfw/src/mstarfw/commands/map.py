"""`mstarfw map IMAGE...`: the flash layout as an ASCII tree, tables (md/html/json) or an SVG. Offline, read only.

Sizes, free space and compression come from `image.flashmap` (the parser behind `list`); with two or more images the
partitions identical to the first image and the application share (`image.compare` shared runs) are marked. Opaque
partitions are shown by offset and length only. `--svg FILE` also writes a picture of what kind of data fills each file
(`image.flashmap_kinds`).
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import JSON, NO_COLOR, OUT, QUIET, emit, fail, handled
from mstarfw.commands.compare import show_left_out
from mstarfw.image import compare as cmp
from mstarfw.image import flashmap as fm
from mstarfw.image import flashmap_html, flashmap_kinds
from mstarfw.image.flashmap_svg import render_svg
from mstarfw.report import Report, Table

BAR = 64
GLYPH = {"boot": "B", "descriptor": "D", "application": "A", "resource": "R", "partition": "P", "opaque": "#", "trailer": "T", "free": ".", "gap": "?"}


def _bar(im: dict) -> str:
    cells = [" "] * BAR
    for e in im["extents"]:
        a, b = e["offset"] * BAR // im["size"], max(e["offset"] * BAR // im["size"] + 1, (e["offset"] + e["length"]) * BAR // im["size"])
        for i in range(a, min(b, BAR)):
            cells[i] = GLYPH[e["kind"]]
    return "[" + "".join(cells) + "]"


def _row(e: dict, mark: str, multi: bool) -> list:
    r = [e["name"], f"{e['offset']:#09x}", f"{e['offset'] + e['length']:#09x}", f"{e['length']:,}", f"{e['inflated']:,}" if e["inflated"] else "",
         f"{e['ratio']:.1%}" if e["ratio"] else "", e["note"]]
    return r + [mark] if multi else r


def _ascii(result: dict) -> str:
    multi = len(result["images"]) > 1
    out = []
    for im in result["images"]:
        t = im["totals"]
        out += [f"{im['label']}  {im['size']:,} B" + ("  (full 16 MiB flash dump)" if t["flash_dump"] else f"  (update package; {t['flash_free_beyond_file']:,} B of the 16 MiB flash not covered)"),
                _bar(im) + "  B boot, D descriptor, A application, R resource, P other part, # opaque, T trailer, . free, ? other"]
        ext = im["extents"]
        for i, e in enumerate(ext):
            mark = fm.same_as_base(result, e["part"], im["label"])
            size = f"{e['length']:>10,} B" + (f"  inflated {e['inflated']:>10,}  ratio {e['ratio']:.1%}" if e["inflated"] else "")
            out.append(f"{'`--' if i == len(ext) - 1 else '|--'} {e['offset']:#09x}  {e['name']:<18} {size}" + (f"  [{mark}]" if mark else "") + (f"  {e['note']}" if e["note"] else ""))
        out.append(f"   used {t['used']:,} B, free (0xFF) {t['free_erased']:,} B, other gaps {t['unclassified_gap']:,} B; compressed parts {t['compressed_stored']:,} B stored / "
                   f"{t['compressed_inflated']:,} B inflated = {t['ratio']:.1%}" if t["ratio"] else f"   used {t['used']:,} B, free (0xFF) {t['free_erased']:,} B")
        out.append("")
    if multi:
        for r in result["application_runs"]:
            out.append(f"application {r['a']} vs {r['b']}: {r['run_count']} shared runs >= {r['min_run']} B, {r['shared_bytes']:,} B = "
                       f"{r['shared_fraction_of_a']:.1%} of {r['a']}, {r['shared_fraction_of_b']:.1%} of {r['b']}")
    return "\n".join(out).rstrip()


def build_report(result: dict, files: list[Path]) -> Report:
    multi = len(result["images"]) > 1
    rep = Report("map", f"flash map of {len(result['images'])} image(s)", subject=", ".join(str(f) for f in files), data=result, legacy_text=_ascii(result))
    cols = ["region", "offset", "end", "stored B", "inflated B", "ratio", "note"] + (["vs first image"] if multi else [])
    for im in result["images"]:
        sec = rep.section(f"{im['label']} ({im['size']:,} B)")
        sec.tables.append(Table(cols, [_row(e, fm.same_as_base(result, e["part"], im["label"]), multi) for e in im["extents"]]))
        t = im["totals"]
        sec.text = (f"{_bar(im)}  used {t['used']:,} B, free (0xFF) {t['free_erased']:,} B, other gaps {t['unclassified_gap']:,} B"
                    + (f"; compressed parts {t['compressed_stored']:,} B stored of {t['compressed_inflated']:,} B inflated = {t['ratio']:.1%}" if t["ratio"] else ""))
    if multi:
        rep.section("Application shared with the first image").tables.append(Table(
            ["image", "runs", "shared B", "of first", "of this", "largest run B"],
            [[r["b"], r["run_count"], f"{r['shared_bytes']:,}", f"{r['shared_fraction_of_a']:.1%}", f"{r['shared_fraction_of_b']:.1%}",
              f"{r['largest']['length']:,}" if r["largest"] else ""] for r in result["application_runs"]]))
        rep.notes.append("shared runs are byte runs of the inflated application (`compare runs`); identical partitions compare inflated content hashes")
    return rep


def map_cmd(images: list[Path] = typer.Argument(..., help="firmware .bin files or ZIPs"), label: list[str] = typer.Option(None, "--label", help="short name per file; repeat"),
            member: str = typer.Option(None, "--member", help="member of a ZIP"), fmt: str = typer.Option("text", "--format",
            help="text, md, html, json, svg or map-html (interactive sector map)"),
            runs: bool = typer.Option(True, "--runs/--no-runs", help="with 2+ images: the application shared-run share (a few seconds per pair)"),
            min_run: int = typer.Option(256, "--min-run", help="shortest run of equal application bytes that counts as shared"), as_json: bool = JSON, out: Path = OUT,
            svg_file: Path = typer.Option(None, "--svg", help="also write a picture to this file: one bar per image, by kind of data, "
            "with every region listed below; an existing file is not overwritten"),
            quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Flash layout of one or more images: regions, sizes, free space, compression; with several, which regions are identical to the first.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        items = cmp.load_inputs(images, label or None, member)
        result = fm.build(items, runs=runs and fmt != "map-html", min_run=min_run)
        if svg_file is not None:
            if svg_file.exists():
                fail(FileExistsError(f"{svg_file} exists; never overwritten"))
            svg_file.parent.mkdir(parents=True, exist_ok=True)
            svg_file.write_text(flashmap_kinds.render(flashmap_kinds.collect(items)), encoding="utf-8")
    if fmt == "map-html" and not as_json:
        page = flashmap_html.render(flashmap_html.view(items, result))
        if out is not None:
            if out.exists():
                fail(FileExistsError(f"{out} exists; never overwritten"))
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(page, encoding="utf-8")
        elif not quiet:
            typer.echo(page, nl=False)
        raise typer.Exit(0)
    rep = build_report(result, images)
    show_left_out(rep, items)
    if fmt == "svg" and not as_json:
        svg = render_svg(result)
        if out is not None:
            if out.exists():
                fail(FileExistsError(f"{out} exists; never overwritten"))
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(svg, encoding="utf-8")
        elif not quiet:
            typer.echo(svg, nl=False)
        raise typer.Exit(0)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.command("map")(map_cmd)
