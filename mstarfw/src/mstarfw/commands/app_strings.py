"""`mstarfw app-strings`: text that lives in the application, not in a string partition.

KTC M27P20 Pro, Cooler Master GP27U and the Dough images have no `0820` string container, so `mstarfw strings` finds
nothing in them. What the application does hold, and this command reads: the factory menu text in the coded OSD
alphabet (see `mstarfw.osdtext`), the 12x18 glyph table that draws it, and identity strings (FW, SDA, panel, build).
The user menu text is in per-language blobs ("language tables", see `mstarfw.menutext`): `menu` lists, `menu-export`
writes one language column, `menu-glyphs` draws glyphs and strings. Offline, read only; export writes a new file.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.image import identify as ident_mod
from mstarfw.formats import cjkmap, menutext, osdtext, stringformats as sf, tables as T
from mstarfw.core.errors import MstarfwError

app_strings_app = typer.Typer(help="Application text outside string partitions: coded OSD tables, glyph table, identity strings. Read only.",
                              no_args_is_help=True)


def _app(path: Path, member: str | None) -> bytes:
    """The application to search, without its closed areas."""
    return _read(path, member)[0]


def _read(path: Path, member: str | None, *, whole: bool = False) -> tuple[bytes, int]:
    """The application, and the run-time address of its first byte. `whole`: as it is in the file, to write a changed copy of it."""
    try:
        app = T.application_for_reading(ident_mod.read_firmware(path, member))
        if whole:
            return app.data, app.base
        say_left_out(app.left_out, app.base, none=app.none, note=app.base_note())
        return app.clean, app.base
    except (MstarfwError, OSError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)


IDENTITY = {"fw": rb"FW/ ?([ -~]{2,30})", "sda": rb"SDA/ ?([ -~]{2,30})", "panel": rb"(K\d{3}[A-Z]{2}-[A-Z0-9]{4,12}|MST9U4_Panel[ -~]{3,40})",
            "chip": rb"(MST9U14V\d|MST9W00V\d)", "size": rb"Size/ ?([ -~]{2,10})"}


def identity_strings(app: bytes) -> dict:
    out = {}
    for k, pat in IDENTITY.items():
        found = list(dict.fromkeys(m.group(1).decode("latin-1") for m in re.finditer(pat, app)))
        if found:
            out[k] = found
    return out


def tables_of(app: bytes, min_bytes: int, min_words: int) -> list[dict]:
    return [{"offset": t["offset"], "end": t["end"], "strings": [s.as_dict() for s in t["strings"]]}
            for t in osdtext.find_coded_tables(app, min_bytes, min_words)]


@app_strings_app.command("list")
@report_command("app-strings list")
def list_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"), member: str = typer.Option(None, help="member of a ZIP"),
             as_json: bool = typer.Option(False, "--json"),
             min_bytes: int = typer.Option(60, help="shortest run of coded text"), min_words: int = typer.Option(8, help="fewest word-like strings in a run"),
             limit: int = typer.Option(60, help="strings shown per table")) -> None:
    """Coded OSD text tables and identity strings of the application of PATH (flash image, ZIP or application.bin).

    Access: reads files only.
    """
    app = _app(path, member)
    tabs = tables_of(app, min_bytes, min_words)
    ident = identity_strings(app)
    glyphs = osdtext.find_glyph_table(app, 40)
    if as_json:
        typer.echo(json.dumps({"application_bytes": len(app), "identity": ident, "coded_tables": tabs,
                               "glyph_table": {"offset": glyphs[0], "glyphs": len(glyphs[1])} if glyphs else None}, indent=1))
        return
    typer.echo(f"{path}: application {len(app)} bytes")
    for k, v in ident.items():
        typer.echo(f"  {k}: {', '.join(v)}")
    typer.echo(f"coded OSD text tables: {len(tabs)} ({sum(len(t['strings']) for t in tabs)} strings)")
    for t in tabs:
        typer.echo(f"  table {t['offset']:#x}-{t['end']:#x}, {len(t['strings'])} strings")
        for s in t["strings"][:limit]:
            typer.echo(f"    {s['offset']:#x}  {s['text']}")
    typer.echo(f"12x18 glyph table: {'none' if not glyphs else f'{len(glyphs[1])} glyphs at {glyphs[0]:#x}'}")
    if not tabs:
        typer.echo("no coded text found; this firmware's menu text is stored some other way [U]")


@app_strings_app.command("export")
@report_command("app-strings export")
def export_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"),
               out: Path = typer.Option(..., "--out", help="new file; never overwritten"),
               fmt: str = typer.Option("json", "--format", help="json, csv, tsv, po or pot"), member: str = typer.Option(None, help="member of a ZIP"),
               min_bytes: int = typer.Option(60, help="shortest run of coded text, in bytes"), min_words: int = typer.Option(8,
               help="fewest word-like strings a run needs to count as a table")) -> None:
    """Write the coded OSD strings as a catalogue (key = table offset and index; language `und`, as no language is known).

    Access: reads files; writes a new catalogue to --out.
    """
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)
    app = _app(path, member)
    cat = sf.Catalog(["und"])
    for t in tables_of(app, min_bytes, min_words):
        for i, s in enumerate(t["strings"]):
            cat.set(f"{t['offset']:x}:{i}", "und", s["text"])
    try:
        out.write_text(sf.dumps(cat, fmt, "und"))
    except MstarfwError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    typer.echo(f"wrote {len(cat.keys)} strings to {out}")


@app_strings_app.command("glyphs")
@report_command("app-strings glyphs")
def glyphs_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"), member: str = typer.Option(None, help="member of a ZIP"),
               index: list[int] = typer.Option(None, "--index", help="glyph index; repeat"),
               as_json: bool = typer.Option(False, "--json")) -> None:
    """Draw glyphs of the 12x18 OSD glyph table as text art (all of them without --index).

    Access: reads files only.
    """
    app = _app(path, member)
    found = osdtext.find_glyph_table(app, 40)
    if not found:
        typer.echo("error: no 12x18 glyph table found", err=True)
        raise typer.Exit(2)
    off, glyphs = found
    pick = index or range(len(glyphs))
    if as_json:
        typer.echo(json.dumps({"offset": off, "glyphs": len(glyphs), "rows": {i: glyphs[i] for i in pick if 0 <= i < len(glyphs)}}))
        return
    typer.echo(f"glyph table at {off:#x}, {len(glyphs)} glyphs of 12x18 (run-length coded)")
    for i in pick:
        if not 0 <= i < len(glyphs):
            typer.echo(f"error: glyph {i} out of range", err=True)
            raise typer.Exit(2)
        typer.echo(f"glyph {i}")
        typer.echo("\n".join(osdtext.render(glyphs[i])))


@app_strings_app.command("menu")
@report_command("app-strings menu")
def menu_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"), member: str = typer.Option(None, help="member of a ZIP"),
             as_json: bool = typer.Option(False, "--json"),
             limit: int = typer.Option(6, help="strings shown per language entry")) -> None:
    """User-menu text: the language tables (one blob per language and page), with the language of each entry.

    Access: reads files only.
    """
    d = menutext.decode_tables(*_read(path, member))
    if as_json:
        out = {"glyph_count": d["glyph_count"], "letters_known": d["decoded"], "languages": menutext.language_set(d),
               "tables": [{"record_at": t["record_at"], "languages": [{k: v for k, v in e.items() if k != "glyphs"} for e in t["languages"]]}
                          for t in d["tables"]]}
        typer.echo(json.dumps(out, indent=1, ensure_ascii=False))
        return
    typer.echo(f"{path}: {len(d['tables'])} language tables, glyph store {d['glyph_count']} glyphs")
    if d["tables"] and not d["decoded"]:
        typer.echo("The letters of this firmware are not known, so the texts below are printed with wrong letters. `mstarfw app-strings list` finds texts "
                   "stored in another way, where the file has them.")
    typer.echo("entries by language label: " + ", ".join(f"{k} {v}" for k, v in menutext.language_set(d).items()))
    for t in d["tables"]:
        typer.echo(f"table at {t['record_at']:#x}: {len(t['languages'])} entries")
        for e in t["languages"]:
            typer.echo(f"  [{e['index']}] {e['language']:<9} " + " | ".join(e["strings"][:limit]))
    if not d["tables"]:
        typer.echo("no language tables found [U]")


@app_strings_app.command("menu-export")
@report_command("app-strings menu-export")
def menu_export_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"),
                    out: Path = typer.Option(..., "--out", help="new file; never overwritten"),
                    column: int = typer.Option(0, "--column", help="record position (language column) to export"),
                    fmt: str = typer.Option("json", "--format", help="json, csv, tsv, po or pot"), member: str = typer.Option(None, help="member of a ZIP"),
                    glyph_tokens: bool = typer.Option(False, "--glyph-tokens", help="keep {glyph:0xNNN} for every CJK glyph instead of the discovered Unicode")) -> None:
    """Write one language column of the menu tables as a catalogue (read-only export); keys are `table offset:string index`.

    CJK glyphs are written as Unicode where `mstarfw font cjk-map` found a code point [I/C]; the others stay `{glyph:0xNNN}`.

    Access: reads files; writes a new catalogue to --out.
    """
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)
    d = menutext.decode_tables(*_read(path, member))
    cat = None
    lang = "und"
    for t in d["tables"]:
        for e in t["languages"]:
            if e["index"] == column:
                lang = lang if cat is not None else e["language"]
                cat = cat or sf.Catalog([lang])
                for i, txt in enumerate(e["strings"] if glyph_tokens else e["unicode"]):
                    cat.set(f"{t['record_at']:x}:{i}", lang, txt)
    if cat is None:
        typer.echo(f"error: no entries at column {column}", err=True)
        raise typer.Exit(2)
    try:
        out.write_text(sf.dumps(cat, fmt, lang))
    except MstarfwError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    typer.echo(f"wrote {len(cat.keys)} strings ({lang}) to {out}")


@app_strings_app.command("menu-glyphs")
@report_command("app-strings menu-glyphs")
def menu_glyphs_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"), member: str = typer.Option(None, help="member of a ZIP"),
                    index: list[int] = typer.Option(None, "--index", help="glyph index; repeat"),
                    table: int = typer.Option(None, help="draw strings of this table number instead"),
                    entry: int = typer.Option(0, help="language entry of --table"), string: int = typer.Option(0, "--string", help="string number of --table")) -> None:
    """Draw glyphs of the proportional menu font (18 rows), or one menu string as text art.

    Access: reads files only.
    """
    d = menutext.decode_tables(*_read(path, member))
    font = d["font"]
    if font is None:
        typer.echo("error: no menu glyph store found", err=True)
        raise typer.Exit(2)
    if table is not None:
        try:
            idxs = d["tables"][table]["languages"][entry]["glyphs"][string]
        except IndexError:
            typer.echo("error: no such table, entry or string", err=True)
            raise typer.Exit(2)
        typer.echo("\n".join(menutext.render_string(font, idxs)))
        return
    for i in index or range(font.count):
        if not 0 <= i < font.count:
            typer.echo(f"error: glyph {i} out of range (0..{font.count - 1})", err=True)
            raise typer.Exit(2)
        ch = menutext.glyph_char(i)
        typer.echo(f"glyph {i:#x} {ch or ''}")
        typer.echo("\n".join(menutext.render_string(font, [i])))


# ---- menu text import ---------------------------------------------------------------------------------------

_TOKEN = re.compile(r"\{glyph:(0[xX][0-9a-fA-F]+|\d+)\}")


def _refine_data() -> dict:
    """data/cjk/refine.json: the few extra glyph -> code point pairs (script `gen_refine.py`); empty when absent."""
    from importlib import resources
    try:
        return json.loads(resources.files("mstarfw").joinpath("data", "cjk", "refine.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"stores": []}


def glyph_maps(font: menutext.PropFont) -> tuple[dict[int, str], dict[str, int]]:
    """(glyph -> character, character -> glyph) of one glyph store: the discovered map (`cjkmap`), the page-0 Latin
    letters and the refinement pairs. [C] pairs win over [I] when two glyphs draw one character."""
    cm = cjkmap.for_font(font)
    fwd: dict[int, str] = dict(menutext.PAGE0)
    rank: dict[str, tuple[int, int]] = {}
    for g, e in (cm.entries.items() if cm else ()):
        fwd[g] = chr(e.cp)
        rank[chr(e.cp)] = min(rank.get(chr(e.cp), (9, 0)), (0 if e.conf == "[C]" else 1, g))
    by_hash = {v["h"]: v["cp"] for st in _refine_data()["stores"] for v in st["map"].values()}
    for i in range(font.count):
        if i not in fwd and (h := cjkmap.bitmap_hash(font, i)) in by_hash:
            fwd[i] = chr(by_hash[h])
            rank.setdefault(fwd[i], (1, i))
    rev = {c: r[1] for c, r in rank.items()}
    for g, c in menutext.PAGE0.items():  # the by-eye Latin letters always stay available
        rev.setdefault(c, g)
    return fwd, rev


def text_to_glyphs(text: str, rev: dict[str, int], count: int) -> list[int]:
    """Glyph indices of Unicode text; `{glyph:0xNNN}` tokens stand for glyphs without a character. ValueError names the culprit."""
    out: list[int] = []
    i = 0
    while i < len(text):
        m = _TOKEN.match(text, i)
        if m:
            g = int(m.group(1), 0)
            if not 0 < g < count or g % 256 in (0, menutext.ESCAPE):
                raise ValueError(f"glyph {g:#x} cannot be written (out of range, or its low byte is 0x00/0xFF)")
            out.append(g)
            i = m.end()
            continue
        g = rev.get(text[i])
        if g is None:
            raise ValueError(f"no glyph for {text[i]!r} (U+{ord(text[i]):04X}): the character is not in the mapped glyph store")
        if g % 256 in (0, menutext.ESCAPE):
            raise ValueError(f"character {text[i]!r} maps to glyph {g:#x}, which the blob coding cannot write")
        out.append(g)
        i += 1
    return out


def encode_blob(strings: list[list[int]]) -> bytes:
    """One language blob: NUL-terminated strings, `0xFF NN` whenever the page changes (a blob starts on page 0)."""
    out = bytearray()
    page = 0
    for s in strings:
        for g in s:
            if g // 256 != page:
                page = g // 256
                out += bytes([menutext.ESCAPE, page])
            out.append(g % 256)
        out.append(0)
    return bytes(out)


def plan_menu_import(app: bytes, cat: sf.Catalog, column: int, language: str | None = None, base: int = menutext.BASE) -> dict:
    """Validate a catalogue against column `column` of the menu tables and build the new blobs.

    Returns {language, blobs: {offset: (old length, new bytes)}, changed, unchanged, problems}. A string that equals the
    stock text of its key (Unicode form or token form) keeps its stock glyphs, so an unedited export imports to the same bytes.
    `base`: the run-time address of the application's first byte."""
    d = menutext.decode_tables(app, base)
    font = d["font"]
    if font is None:
        raise MstarfwError("no menu glyph store in this application")
    fwd, rev = glyph_maps(font)
    lang = language or (cat.languages[0] if len(cat.languages) == 1 else None)
    if lang is None or lang not in cat.languages:
        raise MstarfwError(f"the catalogue has languages {cat.languages}; name one with --language")
    entries = {f"{t['record_at']:x}": e for t in d["tables"] for e in t["languages"] if e["index"] == column}
    if not entries:
        raise MstarfwError(f"no entries at column {column}")
    problems: list[str] = []
    seen: set[str] = set()
    new: dict[str, dict[int, list[int]]] = {k: {} for k in entries}
    for key in cat.keys:
        txt = cat.get(key, lang) if hasattr(cat, "get") else cat.values[key].get(lang)
        if txt is None:
            continue
        table, _, idx = key.partition(":")
        if table not in entries or not idx.isdigit() or int(idx) >= len(entries[table]["glyphs"]):
            problems.append(f"{key}: no such string in column {column} (the number of strings cannot change)")
            continue
        seen.add(key)
        e, i = entries[table], int(idx)
        old = e["glyphs"][i]
        if txt in (e["strings"][i], e["unicode"][i], "".join(fwd.get(g, "{glyph:%#x}" % g) for g in old)):
            continue  # unchanged: keep the stock glyphs
        try:
            new[table][i] = text_to_glyphs(txt, rev, font.count)
        except ValueError as ex:
            problems.append(f"{key}: {ex}")
    blobs: dict[int, tuple[int, bytes]] = {}
    changed = 0
    for table, edits in new.items():
        if not edits:
            continue
        e = entries[table]
        glyphs = [edits.get(i, s) for i, s in enumerate(e["glyphs"])]
        data = encode_blob(glyphs)
        if len(data) > e["length"]:
            problems.append(f"{table}: the column blob would be {len(data)} bytes, the slot holds {e['length']} (the next blob follows directly; "
                            f"shorten the text by {len(data) - e['length']} bytes)")
            continue
        blobs[e["offset"]] = (e["length"], data + b"\0" * (e["length"] - len(data)))
        changed += len(edits)
    return {"language": lang, "blobs": blobs, "changed": changed, "seen": len(seen), "problems": problems}


@app_strings_app.command("menu-import")
@report_command("app-strings menu-import")
def menu_import_cmd(path: Path = typer.Argument(..., help="flash image, ZIP or decompressed application.bin"),
                    catalogue: Path = typer.Argument(..., help="catalogue written by `menu-export` (JSON, CSV, TSV or PO)"),
                    out: Path = typer.Option(..., "--out", help="NEW raw application file; never overwritten"),
                    column: int = typer.Option(..., "--column", help="record position (language column) the catalogue belongs to"),
                    language: str = typer.Option(None, "--language", help="catalogue language, when it holds several"),
                    member: str = typer.Option(None, help="member of a ZIP"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Write the application with the edited menu text of one language column (KTC / Cooler Master / Dough style images).

    Texts are Unicode (the discovered code points) or `{glyph:0xNNN}` tokens; unchanged strings keep their stock glyphs.
    A column blob cannot grow (the next blob follows directly), a shorter one is padded with NULs. Offline; the result is a raw
    application. To put it into an image: `mstarfw unpack IMAGE FOLDER`, copy it over FOLDER/application.bin, then
    `mstarfw pack FOLDER NEW.bin --base IMAGE`. Nothing is signed.

    Access: reads files; writes a new application file to --out. Flashes nothing.
    """
    if out.exists():
        typer.echo(f"error: {out} exists", err=True)
        raise typer.Exit(2)
    app, base = _read(path, member, whole=True)
    try:
        cat = sf.loads(catalogue.read_text(encoding="utf-8"), sf.sniff(catalogue.read_text(encoding="utf-8"), catalogue.name))
        plan = plan_menu_import(app, cat, column, language, base)
    except (MstarfwError, OSError, UnicodeDecodeError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2)
    if plan["problems"]:
        for pr in plan["problems"]:
            typer.echo(f"error: {pr}", err=True)
        raise typer.Exit(2)
    buf = bytearray(app)
    for off, (ln, data) in plan["blobs"].items():
        buf[off:off + ln] = data
    out.write_bytes(bytes(buf))
    info = {"written": str(out), "language": plan["language"], "column": column, "strings_changed": plan["changed"],
            "blobs_rewritten": len(plan["blobs"]), "bytes_changed": sum(a != b for a, b in zip(app, buf))}
    typer.echo(json.dumps(info, indent=1) if as_json else f"wrote {out}: {plan['changed']} strings changed in {len(plan['blobs'])} blob(s)")


def register(app: typer.Typer) -> None:
    app.add_typer(app_strings_app, name="app-strings")
