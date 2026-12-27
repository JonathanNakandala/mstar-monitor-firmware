"""`mstarfw osd ...`: draw the menu text of a firmware image as PNG pictures. Offline, read only; writes new files only.

`osd render IMAGE` draws every menu string per language (contact sheets, or one picture per row) from the string
containers and tNoF fonts (Dell style) or the glyph-index language tables and the 12x18 glyph store (KTC / GP27U style).
`osd preview-langpack IMAGE FILE` draws the text of a language pack (the CSV/TSV/JSON/PO/XLIFF files of `strings export`
and `app-strings menu-export`) with the glyphs of the image, glyphs the image lacks shown as red boxes, without building
firmware. Output is deterministic (fixed palette, no metadata); the report carries a pixel digest per picture.
Not drawn: OSD pictures and icons (0810/0880 bitmaps) and the Unicode of the KTC CJK glyphs (drawn by glyph index) [U].
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import FormatError
from mstarfw.formats import stringformats as sf
from mstarfw.formats.osdrender import Row, Surface, contact_sheet, render_row
from mstarfw.formats.osdsource import Language, OsdSource, face_note, load_source
from mstarfw.image import leftout
from mstarfw.image.nextsteps import new_name
from mstarfw.report import Report, Table

osd_app = typer.Typer(help="Draw OSD menu text from the fonts and string tables as PNG. Offline: writes new files only.", no_args_is_help=True)
FONT = typer.Option(None, "--font", help="LANG=PATH (tNoF file) or LANG=PARTITION (e.g. zh=0122); repeat. Default: the font discovered per language (`mstarfw font map`)")
OUTDIR = typer.Option(Path("out/osd-render"), "--out-dir", "--dir", help="output folder (created; files are never overwritten)")


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-") or "row"


def _pictures(src: OsdSource, lang: Language, rows: list[Row], prefix: str, per_row: bool, rows_per_sheet: int, max_width: int) -> list[dict]:
    """[{name, surface, rows, missing: [description...]}] for one language."""
    chain = src.chain(rows, lang.key)
    out: list[dict] = []
    if per_row:
        for r in rows:
            surf, miss = render_row(chain, r)
            out.append({"name": f"{prefix}_row_{_safe(r.label)}.png", "surface": surf, "rows": 1, "rows_obj": rows, "missing": miss})
        return out
    n = max(1, rows_per_sheet)
    for k in range(0, max(len(rows), 1), n):
        chunk = rows[k : k + n]
        surf, miss = contact_sheet(chain, chunk, max_width)
        out.append({"name": f"{prefix}_sheet{k // n + 1:02d}.png", "surface": surf, "rows": len(chunk), "rows_obj": chunk, "missing": [m for ms in miss for m in ms]})
    return out


def _write(pics: list[dict], outdir: Path, scale: int) -> None:
    """Refuse to overwrite, then write every picture."""
    targets = [outdir / p["name"] for p in pics]
    clash = [t for t in targets if t.exists()]
    if clash:
        more = f" (and {len(clash) - 1} more)" if len(clash) > 1 else ""
        raise FormatError(f"{clash[0]} exists; never overwritten{more}. Name another folder, for example --out-dir {shlex.quote(new_name(str(outdir)))}")
    outdir.mkdir(parents=True, exist_ok=True)
    for t, p in zip(targets, pics):
        surf: Surface = p["surface"]
        t.write_bytes(surf.png(scale))


def _report(name: str, title: str, subject: str, src: OsdSource, items: list[tuple[Language, list[dict]]], outdir: Path, warn_missing: bool) -> Report:
    rep = Report(name, title, subject=subject)
    sec = rep.section("Pictures")
    table, data = [], []
    for lang, pics in items:
        for p in pics:
            s: Surface = p["surface"]
            table.append([p["name"], lang.title, p["rows"], f"{s.width}x{s.height}", len(p["missing"]), s.digest()[:16]])
            data.append({"file": p["name"], "language": lang.key, "rows": p["rows"], "width": s.width, "height": s.height,
                         "missing_glyphs": len(p["missing"]), "pixel_sha256": s.digest()})
        allmiss = sorted({m for p in pics for m in p["missing"]})
        if allmiss:
            shown = ", ".join(allmiss[:12]) + (f" and {len(allmiss) - 12} more" if len(allmiss) > 12 else "")
            rep.add("warn" if warn_missing else "info", "missing-glyphs", f"{lang.title}: {len(allmiss)} character(s) with no glyph, drawn as red boxes: {shown}", "[C]", lang.key)
    sec.tables.append(Table(["file", "language", "rows", "size", "missing", "pixels sha256"], table))
    first = items[0][1][0]["rows_obj"] if items and items[0][1] else []
    rep.notes.append(f"folder {outdir}; glyph source: {face_note(src.chain(first))}")
    rep.data = {"kind": src.kind, "folder": str(outdir), "pictures": data}
    rep.data["left_out"] = leftout.show(rep, src.left_out, src.base)
    return rep


@osd_app.command("render")
def render_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"),
               lang: str = typer.Option(None, "--lang", help="language key or label (en, de, zh-Hans), position from 1, or a comma list; default all"),
               outdir: Path = OUTDIR, member: str = typer.Option(None, "--member", help="member of a ZIP"), font: list[str] = FONT,
               per_row: bool = typer.Option(False, "--per-row", help="one picture per menu row instead of contact sheets"),
               limit: int = typer.Option(0, "--limit", help="only the first N rows of each language (0: all)"),
               rows_per_sheet: int = typer.Option(40, "--rows-per-sheet", help="rows in one contact sheet"),
               max_width: int = typer.Option(1400, "--max-width", help="contact sheet width limit in pixels (longer text is clipped)"),
               scale: int = typer.Option(1, "--scale", min=1, max=8, help="pixel multiplier of the PNG"),
               fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Draw the menu text of IMAGE per language: contact sheets of all rows, or one picture per row.

    Access: reads files; writes PNG files into --out-dir.
    """
    with handled(as_json or fmt == "json"):
        src = load_source(image, member, font)
        langs = src.select(lang)
        items = []
        for lg in langs:
            rows = lg.rows[:limit] if limit > 0 else lg.rows
            items.append((lg, _pictures(src, lg, rows, _safe(lg.key), per_row, rows_per_sheet, max_width)))
        _write([p for _, ps in items for p in ps], outdir, scale)
    emit(_report("osd render", f"{sum(len(ps) for _, ps in items)} picture(s) in {len(items)} language(s)", str(image), src, items, outdir, False),
         fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


@osd_app.command("preview-langpack")
def preview_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), strings: Path = typer.Argument(..., help="catalogue file: csv, tsv, json, po or xliff"),
                lang: str = typer.Option(None, "--lang", help="only these languages of the file (comma list)"),
                outdir: Path = OUTDIR, member: str = typer.Option(None, "--member", help="member of a ZIP"), font: list[str] = FONT,
                per_row: bool = typer.Option(False, "--per-row", help="one picture per text instead of contact sheets"), limit: int = typer.Option(0, "--limit",
                help="only the first N texts of each language (0: all)"),
                rows_per_sheet: int = typer.Option(40, "--rows-per-sheet", help="texts in one contact sheet"), max_width: int = typer.Option(1400, "--max-width",
                help="contact sheet width limit in pixels (longer text is clipped)"),
                scale: int = typer.Option(1, "--scale", min=1, max=8, help="pixel multiplier of the PNG"),
                fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
    """Draw the texts of a language pack with the glyphs of IMAGE; characters the image cannot draw are red boxes (exit 1).

    Access: reads files; writes PNG files into --out-dir.
    """
    with handled(as_json or fmt == "json"):
        src = load_source(image, member, font)
        text = strings.read_text(encoding="utf-8")
        cat = sf.loads(text, sf.sniff(text, strings.name))
        want = [w.strip() for w in lang.split(",")] if lang else list(cat.languages)
        unknown = [w for w in want if w not in cat.languages]
        if unknown:
            raise FormatError(f"{strings.name} has no language {unknown[0]!r}; it has: {', '.join(cat.languages)}")
        items = []
        for name in want:
            rows = [Row(k, t) for k in cat.keys if (t := cat.get(k, name)) not in (None, "")]
            rows = rows[:limit] if limit > 0 else rows
            lg = Language(name, name, rows)
            items.append((lg, _pictures(src, lg, rows, _safe(f"preview_{name}"), per_row, rows_per_sheet, max_width)))
        _write([p for _, ps in items for p in ps], outdir, scale)
    rep = _report("osd preview-langpack", f"preview of {strings.name}: {len(items)} language(s)", str(image), src, items, outdir, True)
    emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)


def register(app: typer.Typer) -> None:
    app.add_typer(osd_app, name="osd")
