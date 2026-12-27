"""`mstarfw font ...`: inspect, draw and edit tNoF fonts (decoded partition content, e.g. extracted parts/0110.bin)."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands import fontdiscover
from mstarfw.commands._adapt import report_command

from mstarfw.formats import images
from mstarfw.codecs.resources import Font
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import fontexchange as fx, fontformats as ff
from mstarfw.formats.fontboxes import Boxer
from mstarfw.formats.fontimages import glyph_png, png_rows

font_app = typer.Typer(help="Inspect, draw and edit tNoF font containers. Offline: writes new files only.", no_args_is_help=True)
fontdiscover.add_commands(font_app)  # `font map` (font per language) and `font cjk-map` (Unicode of the KTC / GP27U glyphs)


def _load(path: Path) -> Font:
    try:
        return Font.parse(path.read_bytes())
    except MstarfwError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)


def _index(f: Font, code: str | None, index: int | None) -> int:
    if (code is None) == (index is None):
        raise typer.BadParameter("give exactly one of --code (e.g. 0x41 or A) or --index")
    if index is None:
        c = ord(code) if len(code) == 1 else int(code, 0)
        index = f.index(c)
        if index is None:
            typer.echo(f"error: code 0x{c:X} is not in the font", err=True)
            raise typer.Exit(2)
    if not 0 <= index < len(f.glyphs):
        typer.echo(f"error: glyph index {index} out of range 0..{len(f.glyphs) - 1}", err=True)
        raise typer.Exit(2)
    return index


@font_app.command()
@report_command("font info")
def info(path: Path = typer.Argument(..., help="tNoF font container file"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Size, depth, glyph count, code blocks.

    Access: reads files only.
    """
    f = _load(path)
    d = {"bpp": f.bpp, "width": f.width, "height": f.height, "glyphs": len(f.glyphs), "stride": f.stride, "rows_of_box_only": f.boxed,
         "row_bytes": f.row_bytes, "blocks": [{"first": a, "last": b, "index": i} for a, b, i in f.blocks]}
    if as_json:
        typer.echo(json.dumps(d, indent=2))
        return
    typer.echo(f"{f.width}x{f.height} px, {f.bpp} bpp, {len(f.glyphs)} glyphs, " + (f"up to {f.stride} bytes stored per glyph (only the rows inside its box)" if f.boxed else f"{f.stride} bytes stored per glyph"))
    for a, b, i in f.blocks:
        typer.echo(f"  codes 0x{a:04X}..0x{b:04X} -> glyph {i}..{i + b - a}")


@font_app.command()
@report_command("font sheet")
def sheet(path: Path = typer.Argument(..., help="tNoF font container file"), out: Path = typer.Option(..., "--out", help="PNG file; an existing one is refused"),
          columns: int = typer.Option(32, help="glyphs per row"), limit: int = typer.Option(None, help="draw only the first N glyphs")) -> None:
    """Draw all glyph cells as one PNG sheet.

    Access: reads files; writes one PNG to --out.
    """
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(images.font_sheet_png(_load(path), columns, limit))
    typer.echo(f"wrote {out}")


@font_app.command()
@report_command("font glyph")
def glyph(path: Path = typer.Argument(..., help="tNoF font container file"), out: Path = typer.Option(..., "--out", help="PNG file; an existing one is refused"),
          code: str = typer.Option(None, help="character code of the glyph, for example 0x41 (give --code or --index)"),
          index: int = typer.Option(None, help="glyph number (give --code or --index)"),
          scale: int = typer.Option(8, help="pixel multiplier")) -> None:
    """Export one glyph (by code or index) as a PNG.

    Access: reads files; writes one PNG to --out.
    """
    f = _load(path)
    i = _index(f, code, index)
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)
    out.write_bytes(glyph_png(f, i, scale))
    typer.echo(f"wrote {out} (glyph {i}, {f.width}x{f.height} x{scale})")


@font_app.command("set-glyph")
@report_command("font set-glyph")
def set_glyph(path: Path = typer.Argument(..., help="tNoF font container file"),
              png: Path = typer.Option(..., "--png", help="PNG exactly one glyph cell in size, scale 1"),
              out: Path = typer.Option(..., "--out", help="new file; never overwritten"),
              code: str = typer.Option(None, help="character code of the glyph to replace (give --code or --index)"), index: int = typer.Option(None,
              help="number of the glyph to replace (give --code or --index)")) -> None:
    """Write a new font container with one glyph replaced. A changed drawing gets a new box, so the spacing follows it.

    Access: reads files; writes a new font file to --out. Flashes nothing.
    """
    f = _load(path)
    i = _index(f, code, index)
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)
    try:
        f.glyphs[i], f.bbox[i] = Boxer(f).place(png_rows(f, png.read_bytes()), i)
        data = ff.finalise(f)
    except MstarfwError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    out.write_bytes(data)
    typer.echo(f"wrote {out} ({len(data)} bytes); put it into an image with: mstarfw replace --part <id> --content {out}")


# ---- folders, standard formats, diff, edits, coverage ---------------------------------------------------------


def _new(out: Path) -> None:
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)


def _fail(e: Exception) -> typer.Exit:
    typer.echo(f"error: {e}", err=True)
    return typer.Exit(2)


def _write_font(f: Font, out: Path) -> None:
    try:
        data = ff.finalise(f)
    except (MstarfwError, ValueError) as e:
        raise _fail(e)
    out.write_bytes(data)
    typer.echo(f"wrote {out} ({len(data)} bytes, {len(f.glyphs)} glyphs, re-parsed OK); put it into an image with: mstarfw replace --part <id> --content {out}")


@font_app.command("export")
@report_command("font export")
def export_cmd(path: Path = typer.Argument(..., help="tNoF font container file"), out: Path = typer.Option(..., "--out", help="new folder")) -> None:
    """One PNG per glyph plus manifest.json (codes, indices, blocks, bpp, size, bbox).

    Access: reads files; writes PNG files and manifest.json into the --out folder.
    """
    f = _load(path)
    _new(out)
    n = ff.export_dir(f, out)
    typer.echo(f"wrote {out} ({n} glyph PNGs + manifest.json)")


@font_app.command("import")
@report_command("font import")
def import_cmd(folder: Path = typer.Argument(..., help="folder made by `font export`"),
               template: Path = typer.Option(..., "--template", help="font that supplies the header words"),
               out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """Rebuild a container from a folder made by `font export` (byte-identical when nothing changed).

    Access: reads files; writes a new font file to --out.
    """
    t = _load(template)
    _new(out)
    try:
        data = ff.import_dir(folder, t)
    except (MstarfwError, OSError) as e:
        raise _fail(e)
    out.write_bytes(data)
    typer.echo(f"wrote {out} ({len(data)} bytes, re-parsed OK)" + ("; identical to the template" if data == template.read_bytes() else ""))


@font_app.command("to-bdf")
@report_command("font to-bdf")
def to_bdf_cmd(path: Path = typer.Argument(..., help="tNoF font container file"),
               out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """Write a BDF (2 and 4 bpp use the antialiased-BDF SIZE extension).

    Access: reads files; writes a BDF file to --out.
    """
    f = _load(path)
    _new(out)
    out.write_text(fx.to_bdf(f))
    typer.echo(f"wrote {out}")


@font_app.command("from-bdf")
@report_command("font from-bdf")
def from_bdf_cmd(bdf: Path = typer.Argument(..., help="BDF font file"), template: Path = typer.Option(..., "--template", help="tNoF font the new container is made from"),
                 out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """New container whose code set and glyphs are the BDF's (cell size and depth come from the template).

    Access: reads files; writes a new font file to --out.
    """
    t = _load(template)
    _new(out)
    try:
        _write_font(ff.apply_codes(t, fx.read_bdf(bdf.read_text(), t)), out)
    except MstarfwError as e:
        raise _fail(e)


@font_app.command("to-psf")
@report_command("font to-psf")
def to_psf_cmd(path: Path = typer.Argument(..., help="tNoF font container file"),
               out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """Write PSF2 (1 bit per pixel; 2 bpp fonts are thresholded at half intensity: lossy).

    Access: reads files; writes a PSF2 file to --out.
    """
    f = _load(path)
    _new(out)
    if f.bpp > 1:
        typer.echo(f"note: {f.bpp} bpp thresholded to 1 bpp", err=True)
    out.write_bytes(fx.to_psf2(f))
    typer.echo(f"wrote {out}")


@font_app.command("from-psf")
@report_command("font from-psf")
def from_psf_cmd(psf: Path = typer.Argument(..., help="PSF2 font file"),
                 template: Path = typer.Option(..., "--template", help="tNoF font the new container is made from"),
                 out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """New container whose code set and glyphs are the PSF2's.

    Access: reads files; writes a new font file to --out.
    """
    t = _load(template)
    _new(out)
    try:
        _write_font(ff.apply_codes(t, fx.read_psf2(psf.read_bytes(), t)), out)
    except MstarfwError as e:
        raise _fail(e)


@font_app.command("render")
@report_command("font render")
def render_cmd(template: Path = typer.Argument(..., help="tNoF font the new container is made from"),
               ttf: Path = typer.Option(..., "--ttf", help="TrueType or OpenType font to draw from"), size: int = typer.Option(..., "--size", help="pixel size"),
               codes: str = typer.Option("", "--codes", help="e.g. 0x41-0x5A,0x3042,xyz"), text: str = typer.Option("", "--text", help="characters to add, as text"),
               baseline: int = typer.Option(None, help="baseline row (default: font ascent, clipped to the cell)"),
               left: bool = typer.Option(False, "--left", help="left-align instead of centring"),
               out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """Rasterise code points from a TTF/OTF (needs Pillow) into a copy of TEMPLATE; adds or replaces those glyphs.

    Access: reads files; writes a new font file to --out.
    """
    t = _load(template)
    _new(out)
    cs = sorted(set(ff.parse_codes(codes) + [ord(c) for c in text if c not in "\r\n"]))
    if not cs:
        raise _fail(ValueError("give --codes and/or --text"))
    try:
        _write_font(ff.add_glyphs(t, fx.render_codes(str(ttf), size, cs, t, baseline, not left)), out)
    except MstarfwError as e:
        raise _fail(e)


@font_app.command("diff")
@report_command("font diff")
def diff_cmd(a: Path = typer.Argument(..., help="tNoF font container file (first)"), b: Path = typer.Argument(..., help="tNoF font container file (second)"),
             as_json: bool = typer.Option(False, "--json"), limit: int = typer.Option(20, help="most differing glyphs to list")) -> None:
    """Coverage and per-glyph pixel differences between two fonts.

    Access: reads files only.
    """
    d = ff.diff_fonts(_load(a), _load(b))
    if as_json:
        typer.echo(json.dumps(d, indent=1))
        return
    typer.echo(f"A: {d['a']['size'][0]}x{d['a']['size'][1]} {d['a']['bpp']} bpp, {d['a']['codes']} codes; B: {d['b']['size'][0]}x{d['b']['size'][1]} {d['b']['bpp']} bpp, {d['b']['codes']} codes")
    typer.echo(f"shared {d['shared']}, only in A {len(d['only_a'])}, only in B {len(d['only_b'])}")
    if not d["comparable"]:
        typer.echo("cell sizes differ: pixels not compared")
    else:
        typer.echo(f"{len(d['differing'])} shared glyphs differ")
        for x in d["differing"][:limit]:
            typer.echo(f"  0x{x['code']:04X}: {x['pixels']} px")


@font_app.command("add")
@report_command("font add")
def add_cmd(path: Path = typer.Argument(..., help="tNoF font container file"),
            png: list[Path] = typer.Option(..., "--png", help="cell-size PNG; repeat, pair with --code"),
            code: list[str] = typer.Option(..., "--code", help="code point for each --png, in the same order"),
            out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """Add (or replace) glyphs under new code points; code blocks and offsets are rebuilt and the result re-parsed.

    Access: reads files; writes a new font file to --out.
    """
    f = _load(path)
    _new(out)
    if len(png) != len(code):
        raise _fail(ValueError("--png and --code must be given the same number of times"))
    try:
        new = {}
        for p, c in zip(png, code):
            cp = ord(c) if len(c) == 1 else int(c, 0)
            new[cp] = png_rows(f, p.read_bytes())
        _write_font(ff.add_glyphs(f, new), out)
    except (MstarfwError, ValueError) as e:
        raise _fail(e)


@font_app.command("remove")
@report_command("font remove")
def remove_cmd(path: Path = typer.Argument(..., help="tNoF font container file"), codes: str = typer.Option(..., "--codes", help="e.g. 0x4E00-0x4E10,xyz"),
               out: Path = typer.Option(..., "--out", help="new file; an existing one is refused")) -> None:
    """Remove code points (their glyphs, if no other code uses them, go too); offsets are rebuilt and re-parsed.

    Access: reads files; writes a new font file to --out.
    """
    f = _load(path)
    _new(out)
    try:
        _write_font(ff.remove_codes(f, ff.parse_codes(codes)), out)
    except (MstarfwError, ValueError) as e:
        raise _fail(e)


@font_app.command("coverage")
@report_command("font coverage")
def coverage_cmd(paths: list[Path] = typer.Argument(..., help="one or more tNoF font files"),
                 text: str = typer.Option(None, "--text", help="text whose characters the fonts must have"),
                 text_file: Path = typer.Option(None, "--text-file", help="file with such text"),
                 strict: bool = typer.Option(False, "--strict", help="exit 1 when any character is missing")) -> None:
    """Scripts each font covers; with --text/--text-file, the characters a font lacks (string updates need glyphs).

    Access: reads files only.
    """
    s = text if text is not None else (text_file.read_text() if text_file else None)
    missing_any = False
    for p in paths:
        f = _load(p)
        typer.echo(f"{p}: {f.width}x{f.height} {f.bpp} bpp, {len(ff.code_map(f))} codes")
        if s is None:
            for r in ff.script_coverage(f):
                size = f" of {r['range_size']}" if r["range_size"] else ""
                typer.echo(f"  {r['script']}: {r['present']}{size} (0x{r['first']:04X}..0x{r['last']:04X})")
            continue
        r = ff.text_coverage(f, s)
        missing_any |= bool(r["missing"])
        typer.echo(f"  {r['checked']} distinct characters, {len(r['missing'])} missing")
        for sc, cs in r["by_script"].items():
            typer.echo(f"    {sc}: " + " ".join(f"{chr(c)!r}(0x{c:04X})" for c in cs))
    if strict and missing_any:
        raise typer.Exit(1)


def register(app: typer.Typer) -> None:
    app.add_typer(font_app, name="font")
