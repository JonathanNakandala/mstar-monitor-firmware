"""`mstarfw font map` and `font cjk-map`: discoveries from the image (font per language; Unicode of the KTC / GP27U glyphs)."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._common import FORMAT, JSON, NO_COLOR, OUT, QUIET, emit, handled
from mstarfw.core.errors import FormatError
from mstarfw.formats import cjkmap, fontmap, menutext
from mstarfw.image import leftout
from mstarfw.image.codescan import header_base
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report, Table


def font_map_report(img: FirmwareImage, subject: str) -> Report:
    rows = fontmap.fonts_for_languages(img)
    rep = Report("font map", f"{len(rows)} language(s) mapped to fonts" if rows else "no string containers: font inventory only", subject=subject)
    if rows:
        sets = fontmap.font_sets(img)
        sec = rep.section("Language to font")
        sec.tables.append(Table(["language", "font", "set", "chars %", "strings %", "missing", "also covers", "evidence"],
                                [[r.language, r.partition, "" if r.font_set is None else r.font_set, r.coverage_pct, r.cells_pct, r.missing,
                                  ", ".join(f"{p} {c}%" for p, c in r.alternatives if c >= r.coverage_pct - 0.05), r.tag] for r in rows.values()],
                                "[C] = coverage and the firmware's font-set rule agree; [I] = coverage only"))
        for r in rows.values():
            if r.missing:
                rep.add("info", "missing-glyph", f"{r.language}: no glyph for {' '.join(f'{c}(U+{ord(c):04X})' for c in r.missing)} in {r.partition}", "[C]", r.language)
        if sets:
            rep.notes.append("font sets in the application: " + "; ".join(f"set {k}: " + ", ".join(f"slot {s} = {p}" for s, p in v.items()) for k, v in sets.items()))
        rep.data = {"languages": {k: v.as_dict() for k, v in rows.items()}, "font_sets": {str(k): {str(s): p for s, p in v.items()} for k, v in sets.items()}}
        return rep
    inv = fontmap.inventory(img)
    rep.section("Fonts in the image").tables.append(Table(["partition", "cell", "bpp", "glyphs", "latin", "cyrillic", "han", "kana", "hangul", "looks built for"],
                                                          [[r[k] for k in ("partition", "cell", "bpp", "glyphs", "latin", "cyrillic", "han", "kana", "hangul", "likely")] for r in inv]))
    glyphs = cjkmap.store_summary(img)
    if glyphs:
        rep.add("info", "glyph-store", f"menu text is glyph-index blobs into a {glyphs['glyphs']}-glyph 12x18 store, not into these fonts; "
                "see `mstarfw font cjk-map`", "[C]")
    else:
        rep.add("info", "no-language-text", "no string container and no glyph-index language tables: there is no per-language text to map to a font [C]; "
                "the table above lists what each font can draw", "[C]")
    rep.data = {"languages": {}, "fonts": inv}
    return rep


def add_commands(font_app: typer.Typer) -> None:
    @font_app.command("map")
    def map_cmd(image: Path = typer.Argument(..., help="firmware image or ZIP"), member: str = typer.Option(None, "--member", help="member of a ZIP"),
                fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
        """Discover which font partition draws each language of IMAGE (coverage of the strings plus the firmware's font-set rule).

        Access: reads files only.
        """
        with handled(as_json or fmt == "json"):
            img = FirmwareImage.read(image, member)
            rep = font_map_report(img, str(image))
            rep.data["left_out"] = leftout.show(rep, leftout.closed_parts(img))
        emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)

    add_cjk_command(font_app)


def _discover(images: list[Path], dell: Path, ref_fonts: list[Path]) -> dict:
    """Run the Unicode discovery (needs Pillow, numpy and system fonts) and return a data-file document."""
    try:
        from mstarfw.formats import cjkdiscover
    except ImportError as e:
        raise FormatError(f"discovery needs Pillow and numpy ({e}); the shipped map in data/cjkmap.json needs neither") from e
    from mstarfw.formats.langpack import string_set_of

    dimg = FirmwareImage.read(dell)
    tn = {f"dell:{n}": f for n, f in fontmap.image_fonts(dimg).items() if n in ("0112", "0122")}
    prior = {}
    imgs = {p.stem: FirmwareImage.read(p) for p in images}
    for p in ref_fonts:
        prior.update({f"{p.stem}:{n}": f for n, f in fontmap.image_fonts(FirmwareImage.read(p)).items() if len(f.glyphs) > 300})
    for k, im in imgs.items():  # a firmware's own Unicode keyed fonts are references too
        tn.update({f"{k}:{n}": f for n, f in fontmap.image_fonts(im).items()})
    tn.update(prior)
    apps, bases = {}, {}
    for k, im in imgs.items():
        if im.app is None or im.app.content is None:
            raise FormatError(f"{k}: no application partition")
        apps[k], bases[k] = im.app.content, header_base(im)
    res = cjkdiscover.discover_stores(apps, string_set_of(dimg), tn, None, None, lambda m: typer.echo(m, err=True), prior, bases)
    stores = [{"firmware": k, **v} for k, v in res.items()]
    return {"schema": cjkmap.SCHEMA, "note": "Discovered by mstarfw font cjk-map --discover: picture matching against reference fonts plus text "
            "evidence from the Dell zh/ja strings. [C] = two independent sources agree, [I] = one source above a threshold; unmapped glyphs are "
            "listed with their best candidates. Not read from code.", "stores": stores}


def _coverage_report(img: FirmwareImage, subject: str) -> Report:
    app = img.app.content if img.app is not None else None
    dec = menutext.decode_tables(app, header_base(img)) if app else None
    font = dec["font"] if dec else None
    rep = Report("font cjk-map", "no glyph store" if font is None else f"{font.count}-glyph 12x18 store", subject=subject)
    if font is None:
        rep.add("info", "no-glyph-store", "no 12x18 glyph store in the application (Dell and LG keep text in flash containers) [C]", "[C]")
        return rep
    cm = cjkmap.for_font(font)
    if cm is None:
        rep.add("warn", "no-map", "no discovered Unicode map matches this glyph store; run with --discover", "[C]")
        return rep
    used: dict[int, set[int]] = {}
    labels: dict[int, str] = {}
    for t in dec["tables"]:
        for e in t["languages"]:
            labels.setdefault(e["index"], e["language"])
            for st in e["glyphs"]:
                used.setdefault(e["index"], set()).update(st)
    rows = []
    for c in sorted(used):
        v = cm.coverage(used[c])
        rows.append([c, labels[c], v["used"], v["mapped"], v["confirmed"], v["inferred"], v["unmapped"], f"{v['percent']}%"])
    every = set().union(*used.values())
    tot = cm.coverage(every)
    rep.section("Coverage by language column").tables.append(Table(["column", "language", "glyphs used", "mapped", "[C]", "[I]", "unmapped", "mapped %"], rows,
                                                                  f"map source: {cm.firmware} ({cm.how})"))
    rep.add("info" if tot["percent"] >= 90 else "warn", "coverage", f"{tot['mapped']} of {tot['used']} used glyphs have a code point ({tot['percent']}%): "
            f"{tot['confirmed']} [C], {tot['inferred']} [I], {tot['unmapped']} unmapped", "[I]")
    rep.data = {"store": cm.firmware, "how": cm.how, "total": tot, "columns": {str(r[0]): {"language": r[1], "used": r[2], "mapped": r[3]} for r in rows}}
    return rep


def add_cjk_command(font_app: typer.Typer) -> None:
    @font_app.command("cjk-map")
    def cjk_cmd(images: list[Path] = typer.Argument(..., help="KTC / GP27U style images (one without --discover)"),
                discover: bool = typer.Option(False, "--discover", help="run the discovery (Pillow, numpy and system fonts) instead of reading data/cjkmap.json"),
                dell: Path = typer.Option(None, "--dell", help="Dell image: its zh / ja strings are the text evidence (with --discover)"),
                ref: list[Path] = typer.Option(None, "--ref-fonts", help="images whose tNoF fonts are extra references, e.g. the LG image (with --discover)"),
                out_file: Path = typer.Option(None, "--write", help="new JSON file for the discovered map (with --discover)"),
                fmt: str = FORMAT, as_json: bool = JSON, out: Path = OUT, quiet: bool = QUIET, no_color: bool = NO_COLOR) -> None:
        """Unicode of the KTC / GP27U menu glyphs: coverage of the shipped map, or `--discover` to derive it from the images.

        Access: reads files; writes a new JSON map only with --discover and --write.
        """
        with handled(as_json or fmt == "json"):
            if not discover:
                if len(images) != 1:
                    raise FormatError("give one image (several only with --discover)")
                rep = _coverage_report(FirmwareImage.read(images[0]), str(images[0]))
            else:
                if dell is None or out_file is None:
                    raise FormatError("--discover needs --dell IMAGE and --write NEW.json")
                if out_file.exists():
                    raise FormatError(f"{out_file} exists; never overwritten")
                doc = _discover(images, dell, ref or [])
                out_file.write_text(json.dumps(doc, indent=0, separators=(",", ":")) + "\n", encoding="utf-8")
                rep = Report("font cjk-map", f"discovered {len(doc['stores'])} store(s)", subject=", ".join(map(str, images)))
                rep.section("Discovered").tables.append(Table(["firmware", "glyphs", "used", "mapped", "unmapped"],
                                                              [[s["firmware"], s["glyphs"], s["used_glyphs"], len(s["map"]), len(s["unmapped"])] for s in doc["stores"]],
                                                              f"written to {out_file}"))
        emit(rep, fmt=fmt, as_json=as_json, out=out, quiet=quiet, no_color=no_color)
