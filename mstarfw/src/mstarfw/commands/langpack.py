"""`mstarfw strings import` and `strings coverage`: the language-pack workflow on an image.

Export is `mstarfw strings export` (XLIFF 1.2/2.0, gettext PO/POT, CSV, TSV, JSON). `strings import IMAGE FILE... --out NEW`
validates the files against the image (glyphs in the language's font, placeholders, length limit, unknown ids and
languages, partition budget), prints a per-language coverage report, and only then writes one new image with every
language applied together. Problems are reported BEFORE anything is written. Offline; never overwrites; signatures are
never recomputed. Logic: `formats/langpack.py`, `image/langimport.py`.
"""

from __future__ import annotations

from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.commands.strings import strings_app
from mstarfw.formats import fontmap
from mstarfw.formats import langpack as lp
from mstarfw.image import emulator_only
from mstarfw.image.langimport import plan_import
from mstarfw.image.model import FirmwareImage
from mstarfw.image.writer import write_new
from mstarfw.report import Report, Table

FONT = typer.Option(None, "--font", help="LANG=PATH (tNoF file) or LANG=PARTITION (e.g. en=0112); repeat. Default: the font discovered per language (`mstarfw font map`)")
LANGS = typer.Option(None, "--languages", help="comma separated language names (default: en,es,fr,de,pt,ru,zh,ja for 8 languages)")


def _cov_table(rows: list[dict], caption: str) -> Table:
    return Table(["language", "ids", "own text", "alias", "empty", "glyph-missing texts", "missing chars"],
                 [[r["language"], r["ids"], r["own"], r["alias"], r["empty"],
                   "n/a (no --font)" if r["glyph_missing_texts"] is None else r["glyph_missing_texts"], r["missing_chars"]] for r in rows], caption)


def _cost_sections(rep: Report, plan) -> None:
    """Cost, budget, suggestions, equivalent encodings and slot growth (the `cost` data of an import plan)."""
    c = plan.cost
    if not c:
        return
    sec = rep.section("Slot budget")
    sec.tables.append(Table(["partition", "slot", "stock stream", "free before", "all edits cost", "sum of single costs", "interaction",
                             "need after", "headroom after", "fits"],
                            [[k, g["slot"], g["base_stream"], g["free_before"], g["together_cost"], g["sum_of_alone"],
                              "approx." if g["interaction"] is None else g["interaction"], g["need_after"], g["headroom_after"],
                              "no" if g["over"] else "yes"] for k, g in c["groups"].items()],
                            "bytes; stream + 8 bytes (size, BE EF, CRC-16) must fit the slot; " + c["method_note"]))
    rows = [[e["group"], e["id"], e["language"], e["old_bytes"], e["new_bytes"], e["alone_cost"], "yes" if e["alone_over"] else "",
             "" if e["method"] == "gzip133" else "approx. (zlib)"] for e in c["edits"]]
    rep.section("Cost per edit").tables.append(Table(["partition", "id", "language", "old text bytes", "new text bytes", "compressed cost",
                                                      "over alone", "method"], rows, "marginal compressed bytes of each edit applied alone"))
    for label, g in c["groups"].items():
        if not g["over"]:
            rep.add("ok", "budget", f"{label}: all edits fit, headroom {g['headroom_after']} bytes", "[C]", label)
            continue
        fo = g["first_over_edit"]
        rep.add("fail", "over-budget", f"{label}: the import needs {g['need_after']} bytes, the slot is {g['slot']} (over by {-g['headroom_after']}); "
                f"in file order the first edit that no longer fits is {fo['id']} {fo['language']}", "[C]", label)
        s = plan.suggestions.get(label, {})
        sug = s.get("candidates", [])
        if sug:
            chosen = {(x["id"], x["language"]) for x in s["chosen"]}
            rep.section(f"Shortening suggestions {label}").tables.append(Table(
                ["id", "language", "change", "from", "to", "saves bytes", "chars lost", "in smallest set"],
                [[x["id"], x["language"], x["kind"], x["from"], x["to"], x["saves_bytes"], x["chars_removed"],
                  "yes" if (x["id"], x["language"]) in chosen else ""] for x in sug],
                "proxy-measured savings; text is never changed for you"))
            rep.add("info", "suggest", f"{label}: applying the suggested set {'fits' if s['fits_with_chosen'] else 'still does not fit'} "
                    f"(gzip133 headroom {s['headroom_with_chosen']} bytes)", "[C]", label)
        if s.get("drop_instead"):
            rep.add("info", "drop", f"{label}: dropping these edits fits: " + ", ".join(f"{d['id']} {d['language']} ({d['cost']} B)" for d in s["drop_instead"]), "[C]", label)
        enc = plan.encoders.get(label, [])
        if enc:
            rep.section(f"Equivalent encodings {label}").tables.append(Table(["encoder", "size", "stock"], [[e["encoder"], e["size"], e["stock"]] for e in enc[:6]],
                                                                          "only gzip133 -9 is stock; other streams are valid DEFLATE but firmware acceptance is [U]; use --encoder smallest to opt in"))
        gr = plan.growth.get(label)
        if gr:
            rep.add("info", "slot-growth", f"{label}: {gr['free_after_slot']} free bytes after the slot (next partition {gr['next_partition']}); "
                    f"needs {gr['growth']} more bytes; a resize would move {', '.join(gr.get('moved', [])) or 'nothing'}"
                    + "; preflight after a resize: " + ("; ".join(f"{x['id']} FAIL: {x['detail']}" for x in gr.get("preflight", []) if x["status"] == "FAIL") or "no failure")
                    if "resize" not in gr else f"{label}: resize {gr['resize']}", "[I]", label)
    if plan.dropped:
        rep.section("Dropped by --fit").tables.append(Table(["id", "language", "text", "reason"], [[d["id"], d["language"], d["to"], d["reason"]] for d in plan.dropped]))
        rep.add("warn", "fit-dropped", f"--fit left out {len(plan.dropped)} edit(s): " + ", ".join(f"{d['id']} {d['language']}" for d in plan.dropped), "[C]")


def import_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"),
               files: list[Path] = typer.Argument(..., help="XLIFF/PO/CSV/TSV/JSON files, or directories of them (`strings export` output)"),
               new_image: Path = typer.Option(None, "--out-image", "-o", help="NEW image file; omit with --dry-run"),
               font: list[str] = FONT, languages: str = LANGS, max_chars: int = typer.Option(None, "--max-chars", help="longest text in characters"),
               allow_missing_glyphs: bool = typer.Option(False, "--allow-missing-glyphs", help="write even if a text needs a glyph the font lacks"),
               dry_run: bool = typer.Option(False, "--dry-run", help="validate and report only"), member: str = typer.Option(None, help="member of a ZIP"),
               fit: bool = typer.Option(False, "--fit", help="apply your edits in priority order and drop the ones that no longer fit (text is never changed)"),
               priority: Path = typer.Option(None, "--priority", help="priority list for --fit: one `ID` or `ID LANG` per line, most important first"),
               encoder: str = typer.Option("stock", "--encoder", help="stock (gzip 1.3.3 -9) or smallest (best equivalent DEFLATE; firmware acceptance unverified)"),
               cost: bool = typer.Option(False, "--cost", help="print the compressed cost of every edit and the slot budget (always on with --dry-run)"),
               acknowledge_possible_signature: bool = typer.Option(False, "--acknowledge-possible-signature",
                                                                   help="allow editing an image with a signature-looking trailer (never recomputed)"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Validate language-pack FILES against IMAGE and write ONE new image with all languages applied.

    Access: reads files; writes one new image to --out-image; with --dry-run nothing.
    """
    _run(image, files, new_image, font, languages, max_chars, allow_missing_glyphs, dry_run, member, fit, priority, encoder, cost,
         acknowledge_possible_signature, fmt, as_json, out, quiet, no_color)


def _run(image, files, new_image, font, languages, max_chars, allow_missing_glyphs, dry_run, member, fit, priority, encoder, cost,
         acknowledge_possible_signature, fmt, as_json, out, quiet, no_color) -> None:
    j = as_json or fmt == "json"
    if new_image is None and not dry_run:
        raise typer.BadParameter("give --out-image (or --dry-run)")
    with handled(j):
        img = FirmwareImage.read(image, member)
        cat = lp.load_catalog(lp.gather_files(files))
        fonts = fontmap.font_specs(img, lp.parse_font_specs(font, img))  # discovered font per language unless --font names one
        if encoder not in ("stock", "smallest"):
            raise typer.BadParameter("--encoder is stock or smallest")
        pri = lp.parse_priority(priority.read_text()) if priority else None
        plan = plan_import(img, cat, fonts=fonts, max_chars=max_chars, allow_missing_glyphs=allow_missing_glyphs,
                           languages=languages.split(",") if languages else None, acknowledge_possible_signature=acknowledge_possible_signature,
                           cost=cost or dry_run, fit=fit, priority=pri, encoder=encoder)
    rep = Report("strings import", f"language pack for {image}", subject=str(image))
    v = plan.validation
    for i in v.issues:
        if i.severity == "error":
            rep.add("warn" if i.kind == "glyph" and allow_missing_glyphs else "fail", i.kind, i.message, "[C]", f"{i.column} id {i.key}".strip())
    for b in plan.blockers:
        if b.startswith("rebuild refused"):
            rep.add("fail", "rebuild", b, "[C]")
    for lang in plan.missing_languages:
        rep.add("info", "missing-language", f"no text for {lang} in the import; it is left as it is", "[C]", lang)
    for w in cat.warnings:
        rep.add("info", "import-note", w, "[C]")
    grew = v.of("grew")
    if grew:
        rep.add("info", "grew", f"{len(grew)} entries are longer than before (the partition budget decides; see rebuild)", "[C]")
    rep.section("Coverage before").tables.append(_cov_table(plan.coverage_before, "per language, as the image is"))
    if plan.coverage_after:
        rep.section("Coverage after").tables.append(_cov_table(plan.coverage_after, "per language, after the import"))
    _cost_sections(rep, plan)
    changed = (plan.apply_report or {}).get("changed", [])
    if changed:
        per: dict[str, int] = {}
        for c in changed:
            per[c["language"]] = per.get(c["language"], 0) + 1
        rep.section("Edits").tables.append(Table(["language", "texts changed"], [[k, n] for k, n in per.items()]))
    written = None
    if not plan.blockers and not dry_run and plan.image is not None:
        with handled(j):
            write_new(plan.image, new_image)
        written = str(new_image)
        rep.add("ok", "written", f"wrote {new_image} ({len(plan.changes)} partition(s) rebuilt)" if plan.changes else f"no edits: wrote {new_image} identical to the input", "[C]")
    elif plan.blockers:
        rep.add("fail", "blocked", "nothing written: fix the problems above" + (" (a missing glyph can be accepted with --allow-missing-glyphs)" if v.of("glyph") and not allow_missing_glyphs else ""), "[C]")
    rep.data = {"changed": len(changed), "unchanged": (plan.apply_report or {}).get("unchanged"), "cells_to_change": v.cells,
                "issues": [i.as_dict() for i in v.issues], "missing_languages": plan.missing_languages, "blockers": plan.blockers,
                "partition_changes": plan.changes, "written": written, "cost": plan.cost, "suggestions": plan.suggestions,
                "slot_growth": plan.growth, "encoders": plan.encoders, "dropped": plan.dropped, "coverage_before": plan.coverage_before, "coverage_after": plan.coverage_after}
    if written is not None:
        emulator_only.mark(rep, img.to_bytes(), plan.image.to_bytes())
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def coverage_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), font: list[str] = FONT, languages: str = LANGS,
                 member: str = typer.Option(None, help="member of a ZIP"),
                 fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Per-language text and glyph coverage of the string partitions of IMAGE.

    Access: reads files only.
    """
    with handled(as_json or fmt == "json"):
        img = FirmwareImage.read(image, member)
        fonts = fontmap.font_specs(img, lp.parse_font_specs(font, img))  # discovered font per language unless --font names one
        rows = lp.coverage(lp.string_set_of(img, languages.split(",") if languages else None), fonts)
    rep = Report("strings coverage", f"string coverage of {image}", subject=str(image))
    rep.section("Languages").tables.append(_cov_table(rows, "own text = a text of its own; alias = same as another language; empty = no text"))
    for r in rows:
        if r["glyph_missing_texts"]:
            rep.add("warn", "glyph", f"{r['glyph_missing_texts']} texts need glyphs the font lacks: {r['missing_chars']}", "[C]", r["language"])
    rep.data = {"coverage": rows}
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def cost_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), files: list[Path] = typer.Argument(..., help="import files, as for `strings import`"),
             font: list[str] = FONT,
             languages: str = LANGS, member: str = typer.Option(None, help="member of a ZIP"),
             acknowledge_possible_signature: bool = typer.Option(False, "--acknowledge-possible-signature", help="accepted for symmetry; nothing is written"),
             fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """What FILES would cost in compressed bytes per edit, the slot budget, and how to make an over-budget import fit. Writes nothing.

    Access: reads files only.
    """
    _run(image, files, None, font, languages, None, False, True, member, False, None, "stock", True, acknowledge_possible_signature,
         fmt, as_json, out, quiet, no_color)


def register(app: typer.Typer) -> None:
    strings_app.command("import")(import_cmd)
    strings_app.command("cost")(cost_cmd)
    strings_app.command("coverage")(coverage_cmd)
