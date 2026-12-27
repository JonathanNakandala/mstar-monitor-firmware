"""`mstarfw strings ...` and `mstarfw resources`: read, check, export and update the string containers of an image.
Offline: writes new files only, never overwrites, flashes nothing. The model is `formats.stringset`.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer

from mstarfw.commands._adapt import report_command, say_left_out

from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.codecs.resources import Font
from mstarfw.formats import fontmap
from mstarfw.formats import stringformats as sf
from mstarfw.image import leftout
from mstarfw.image.model import FirmwareImage
from mstarfw.formats.stringset import StringSet

strings_app = typer.Typer(help="List, check, export and update string containers, all languages together. New files only.",
                          no_args_is_help=True)

# ---- command line --------------------------------------------------------------------------------------------


def _fail(e: Exception) -> None:
    typer.echo(f"error: {e}", err=True)
    raise typer.Exit(2)


SAMPLE = ("0827",)  # a second set of menu texts, on monitors whose own menu text is in the application


def _load(source: Path, languages: str | None, *, view: bool = False) -> StringSet:
    """`view`: for a command that only reads. It says what was left out; a command that writes containers gets the closed rule."""
    try:
        ss = StringSet.load(source, languages.split(",") if languages else None, view=view)
        if view and ss.left_out is not None:
            say_left_out(ss.left_out, none=leftout.NO_PARTITION)
            if tuple(g.label for g in ss.groups) == SAMPLE:
                typer.echo("note: this file keeps its own menu text in the application (`mstarfw app-strings menu`); 0827 is a small set beside it", err=True)
        return ss
    except (MstarfwError, OSError) as e:
        _fail(e)


def _fonts(specs: list[str] | None, source: Path | None = None) -> dict[str, Font]:
    """`--font LANG=PATH` fonts; for an image SOURCE the font discovered per language (`mstarfw font map`) fills the rest."""
    out = {}
    for s in specs or []:
        lang, eq, p = s.partition("=")
        if not eq:
            _fail(FormatError(f"--font wants LANG=PATH, got {s!r}"))
        try:
            out[lang] = Font.parse(Path(p).read_bytes())
        except (MstarfwError, OSError) as e:
            _fail(e)
    if source is not None:
        try:
            out = fontmap.font_specs(FirmwareImage.read(source), out)
        except (MstarfwError, OSError):  # a bare string container has no fonts: nothing to discover
            pass
    return out


def _new_file(path: Path, data: bytes | str) -> None:
    if path.exists():
        _fail(FileExistsError(f"{path} exists; never overwritten"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)


LANG_OPT = typer.Option(None, "--languages", help="comma separated language names (default: en,es,fr,de,pt,ru,zh,ja for 8 languages)")


@strings_app.command("list")
@report_command("strings list")
def list_cmd(source: Path = typer.Argument(..., help="a string container file, or a firmware image"),
             lang: str = typer.Option(None, "--lang", help="language column (default: the first)"),
             grep: str = typer.Option(None, "--grep", help="only texts containing this"),
             missing: bool = typer.Option(False, "--missing", help="only ids without text of their own in --lang"),
             languages: str = LANG_OPT, as_json: bool = typer.Option(False, "--json")) -> None:
    """List string ids and texts of one language (a container file, or an image).

    Access: reads files only.
    """
    ss = _load(source, languages, view=True)
    rows = []
    try:
        hits = ss.find_lang(lang or ss.columns()[0])
    except FormatError as e:
        _fail(e)
    for g, li in hits:
        for sid in range(g.count()):
            t, st = g.resolve(li, sid), g.status(li, sid)
            if grep and grep not in t or missing and (st == "literal" or not g.resolve(0, sid)):
                continue
            rows.append({"id": ss.key(g, sid), "status": st, "text": t})
    if as_json:
        typer.echo(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    for r in rows:
        typer.echo(f"{r['id']:>6}  {r['status']:<9} {r['text']!r}")


@strings_app.command("get")
@report_command("strings get")
def get_cmd(source: Path = typer.Argument(..., help="a string container file, or a firmware image"), sid: str = typer.Argument(..., metavar="ID", help="string id"),
            languages: str = LANG_OPT,
            as_json: bool = typer.Option(False, "--json")) -> None:
    """One id in every language, with how each entry is stored.

    Access: reads files only.
    """
    ss = _load(source, languages, view=True)
    try:
        g, n = ss.locate(sid)
        if not 0 <= n < g.count():
            raise FormatError(f"no id {n} (0..{g.count() - 1})")
    except FormatError as e:
        _fail(e)
    rows = [{"language": ss.column(g, lang), "status": g.status(li, n), "text": g.resolve(li, n)} for li, lang in enumerate(g.langs)]
    if as_json:
        typer.echo(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    for r in rows:
        typer.echo(f"{r['language']:<10} {r['status']:<9} {r['text']!r}")


def _finish(ss: StringSet, out: Path, rep: dict, report: Path | None) -> None:
    files = ss.serialise()
    written = []
    if len(files) == 1 and out.suffix != "":
        _new_file(out, next(iter(files.values())))
        written.append(str(out))
    else:
        for label, data in files.items():
            p = out / f"{label}.bin"
            _new_file(p, data)
            written.append(str(p))
    rep["written"] = written
    if report:
        _new_file(report, json.dumps(rep, ensure_ascii=False, indent=1) + "\n")


@strings_app.command("set")
@report_command("strings set")
def set_cmd(source: Path = typer.Argument(..., help="a string container file, or a firmware image"), sid: str = typer.Argument(..., metavar="ID", help="string id"),
            set_: list[str] = typer.Option(..., "--set", help="LANG=TEXT, repeat for several languages"),
            out: Path = typer.Option(..., "--out", help="new container file (or directory for an image source)"),
            languages: str = LANG_OPT, max_chars: int = typer.Option(None, "--max-chars", help="longest text allowed, in characters"),
            font: list[str] = typer.Option(None, "--font", help="LANG=PATH of a tNoF font (default for an image: the font discovered per language)")) -> None:
    """Change one string id in one or several languages in one operation; writes new container file(s).

    Access: reads files; writes new container files to --out.
    """
    ss = _load(source, languages)
    cat = sf.Catalog([])
    for item in set_:
        lang, eq, text = item.partition("=")
        if not eq:
            _fail(FormatError(f"--set wants LANG=TEXT, got {item!r}"))
        cat.set(sid, lang, text)
    try:
        rep = ss.apply(cat, max_chars, _fonts(font, source))
        if rep["unknown_ids"] or rep["unknown_languages"] or rep["encoding_problems"]:
            raise FormatError("refused: " + json.dumps({k: rep[k] for k in ("unknown_ids", "unknown_languages", "encoding_problems") if rep[k]}, ensure_ascii=False))
        _finish(ss, out, rep, None)
    except MstarfwError as e:
        _fail(e)
    typer.echo(json.dumps({k: rep[k] for k in ("changed", "unchanged", "warnings", "written", "container_size")}, ensure_ascii=False, indent=1))


@strings_app.command("check")
@report_command("strings check")
def check_cmd(source: Path = typer.Argument(..., help="a string container file, or a firmware image"), languages: str = LANG_OPT,
              max_chars: int = typer.Option(None, "--max-chars", help="longest text allowed, in characters"),
              font: list[str] = typer.Option(None, "--font", help="LANG=PATH, repeat (default for an image: the discovered font per language)"), as_json: bool = typer.Option(False, "--json")) -> None:
    """Consistency across languages: counts, aliases, missing translations, length limit, characters absent from a font.

    Access: reads files only.
    """
    ss = _load(source, languages, view=True)
    issues = ss.check(_fonts(font, source), max_chars)
    miss = ss.missing()
    if as_json:
        typer.echo(json.dumps({"issues": issues, "missing_own_text": {g: {l: len(v) for l, v in d.items()} for g, d in miss.items()}}, ensure_ascii=False, indent=1))
    else:
        for g in ss.groups:
            typer.echo(f"container {g.label}: {len(g.langs)} languages, {g.count()} ids")
            for lang, ids in miss[g.label].items():
                typer.echo(f"  {lang}: {len(ids)} ids without text of their own (alias or empty)")
        for i in issues:
            typer.echo(f"{i['severity']:<7} {i['container']}/{i['language']} id {i['id']}: {i['message']}")
        typer.echo(f"{len(issues)} issue(s)")
    raise typer.Exit(1 if any(i["severity"] == "error" for i in issues) else 0)


@strings_app.command("export")
@report_command("strings export")
def export_cmd(source: Path = typer.Argument(..., help="a string container file, or a firmware image"),
               fmt: str = typer.Option(..., "--format", help="po, pot, csv, tsv, json, xliff, xliff2"),
               out: Path = typer.Option(..., "--out", help="file (csv, tsv, json) or new directory (po, pot, xliff: one file per language)"),
               reference: str = typer.Option(None, "--reference", help="language used as msgid / XLIFF source (default: first)"),
               inherit: bool = typer.Option(False, "--inherit", help="fill alias cells with the text they point to"),
               languages: str = LANG_OPT) -> None:
    """Export all languages in an interchange format.

    Access: reads files; writes the exported catalogue to --out.
    """
    if fmt not in sf.FORMATS:
        _fail(FormatError(f"unknown format {fmt}"))
    ss = _load(source, languages, view=True)
    try:
        cat = ss.catalog(inherit, reference)
        warn: list[str] = []
        if fmt in sf.PER_LANGUAGE:
            if fmt == "pot":
                _new_file(out / "strings.pot", sf.dumps(cat, "pot"))
                names = [str(out / "strings.pot")]
            else:
                ext = {"po": "po", "xliff": "xlf", "xliff2": "xlf"}[fmt]
                names = []
                for lang in cat.languages:
                    p = out / f"{lang.replace('/', '_')}.{ext}"
                    _new_file(p, sf.to_xliff(cat, lang, "1.2" if fmt == "xliff" else "2.0", warn) if fmt != "po" else sf.to_po(cat, lang))
                    names.append(str(p))
        else:
            _new_file(out, sf.dumps(cat, fmt))
            names = [str(out)]
    except MstarfwError as e:
        _fail(e)
    typer.echo(f"wrote {len(names)} file(s): {', '.join(names)}")
    for w in warn:
        typer.echo(f"warning: {w}", err=True)


@strings_app.command("set-many")
@report_command("strings set-many")
def set_many_cmd(source: Path = typer.Argument(..., help="a string container file, or a firmware image"),
                 file: list[Path] = typer.Option(..., "--file", help="import file (repeat for per-language PO / XLIFF)"),
                 out: Path = typer.Option(..., "--out", help="new container file (single container) or new directory"),
                 fmt: str = typer.Option(None, "--format", help="default: from the file name or content"),
                 report: Path = typer.Option(None, "--report", help="new JSON file"), dry_run: bool = typer.Option(False, "--dry-run",
                 help="apply in memory and report; write no container"),
                 languages: str = LANG_OPT, max_chars: int = typer.Option(None, "--max-chars", help="longest text allowed, in characters"),
                 font: list[str] = typer.Option(None, "--font", help="LANG=PATH, repeat (default for an image: the discovered font per language)"),
                 allow_problems: bool = typer.Option(False, "--allow-problems", help="write even if some cells could not be applied")) -> None:
    """Apply an import file (PO/CSV/TSV/JSON/XLIFF) across languages; writes NEW container files plus a report.

    Access: reads files; writes new container files to --out and a report to --report; with --dry-run only the report.
    """
    ss = _load(source, languages)
    try:
        cats = []
        for f in file:
            text = f.read_text(encoding="utf-8-sig")
            cats.append(sf.loads(text, fmt or sf.sniff(text, f.name)))
        rep = ss.apply(sf.merge(cats), max_chars, _fonts(font, source))
        bad = rep["unknown_ids"] or rep["unknown_languages"] or rep["encoding_problems"]
        if not dry_run and not (bad and not allow_problems):
            _finish(ss, out, rep, report)
        elif report and not out.exists() and not report.exists():
            _new_file(report, json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
    except (MstarfwError, OSError, UnicodeDecodeError) as e:
        _fail(e)
    typer.echo(json.dumps({"changed": len(rep["changed"]), "unchanged": rep["unchanged"], "blank_ignored": rep["ignored_blank"],
                           "unknown_ids": rep["unknown_ids"], "unknown_languages": rep["unknown_languages"],
                           "encoding_problems": rep["encoding_problems"], "grew": rep["grew"], "warnings": rep["warnings"],
                           "container_size": rep["container_size"], "written": rep.get("written", [])}, ensure_ascii=False, indent=1))
    if bad and not allow_problems and not dry_run:
        typer.echo("refused to write: fix the problems above or pass --allow-problems", err=True)
        raise typer.Exit(1)


def register(app: typer.Typer) -> None:
    app.add_typer(strings_app, name="strings")
