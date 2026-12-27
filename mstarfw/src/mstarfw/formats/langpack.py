"""Language-pack validation: what an import file would change, and whether it is safe to write.

`validate` looks at the cells of a catalogue that differ from the current text of a `StringSet` and reports, per cell:
characters missing from the language's font (glyph coverage), placeholders (`%d`, `%1$s`, `{0}`) that were dropped or
added compared with the current text, a length limit, and growth in bytes. `coverage` counts, per language column, the
ids that have text of their own, are aliases or are empty, and (with a font) how many texts need a missing glyph.
Pure functions over `StringSet`; nothing is written. Standard library only.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.codecs.resources import Font, StringContainer
from mstarfw.core.errors import FormatError
from mstarfw.formats import stringformats as sf
from mstarfw.formats.stringset import Group, StringSet, encode_text, lang_names

PLACEHOLDER = re.compile(r"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?(?:hh|h|ll|l|z)?[diouxXeEfgGcsp]|%%|\{[A-Za-z0-9_]*\}")
IMPORT_SUFFIXES = {".po": "po", ".pot": "po", ".xlf": "xliff", ".xliff": "xliff", ".csv": "csv", ".tsv": "tsv", ".json": "json"}


@dataclass
class Issue:
    severity: str  # error | warning | info
    kind: str  # glyph | placeholder | length | encoding | unknown-id | unknown-language | missing-language | grew
    column: str
    key: str
    message: str

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Validation:
    issues: list[Issue] = field(default_factory=list)
    cells: int = 0  # cells that would change

    def of(self, *kinds: str, severity: str | None = None) -> list[Issue]:
        return [i for i in self.issues if i.kind in kinds and (severity is None or i.severity == severity)]


def placeholders(text: str) -> Counter:
    return Counter(PLACEHOLDER.findall(text))


def missing_chars(text: str, font: Font) -> list[str]:
    return sorted({ch for ch in text if ord(ch) >= 0x20 and font.index(ord(ch)) is None})


def string_set_of(img, languages: list[str] | None = None) -> StringSet:
    """A `StringSet` over every `mst-strings` partition of a `FirmwareImage` (opaque partitions are never read)."""
    groups, sizes = [], {}
    for p in img.parts:
        if p.opaque or p.content is None or p.kind != "mst-strings":
            continue
        c = StringContainer.parse(p.content)
        groups.append(Group(p.label(), c, lang_names(len(c.languages), languages)))
        sizes[p.label()] = len(p.content)
    if not groups:
        raise FormatError("this image has no string partition (KTC, Cooler Master and Dough keep their text in the application)")
    return StringSet(groups, "", sizes)


def font_for(spec: str, img) -> Font:
    """`PATH` of a tNoF font file, or a partition id (`0112`) of the image."""
    if len(spec) <= 4 and not Path(spec).exists():
        try:
            ident = int(spec, 16)
        except ValueError:
            raise FormatError(f"--font: {spec!r} is neither a file nor a partition id") from None
        if not img.has_part(ident) or img.part(ident).opaque or img.part(ident).kind != "tnof-font":
            raise FormatError(f"--font: partition {spec} is not a font")
        return Font.parse(img.part(ident).content)
    try:
        return Font.parse(Path(spec).read_bytes())
    except OSError as e:
        raise FormatError(f"--font: {e}") from e


def gather_files(paths: list[Path]) -> list[tuple[Path, str]]:
    """Import files: given files, or every recognised file of a directory, with their format."""
    out = []
    for p in paths:
        files = sorted(q for q in p.iterdir() if q.suffix.lower() in IMPORT_SUFFIXES) if p.is_dir() else [p]
        for f in files:
            out.append((f, IMPORT_SUFFIXES.get(f.suffix.lower(), "")))
    if not out:
        raise FormatError("no import files")
    return out


def load_catalog(files: list[tuple[Path, str]]) -> sf.Catalog:
    cats = []
    for f, fmt in files:
        try:
            text = f.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            raise FormatError(f"{f}: {e}") from e
        cats.append(sf.loads(text, fmt or sf.sniff(text, f.name)))
    return sf.merge(cats)


def _cell_font(fonts: dict[str, Font], ss: StringSet, g: Group, lang: str) -> Font | None:
    return fonts.get(lang) or fonts.get(ss.column(g, lang))


def validate(ss: StringSet, cat: sf.Catalog, fonts: dict[str, Font] | None = None, max_chars: int | None = None) -> Validation:
    """Check `cat` against `ss` without changing it."""
    fonts = fonts or {}
    v = Validation()
    known = {lang for g in ss.groups for lang in g.langs} | set(ss.columns())
    for lang in cat.languages:
        if lang not in known:
            v.issues.append(Issue("error", "unknown-language", lang, "", f"the image has no language {lang!r}; known: {', '.join(ss.columns())}"))
    unknown = {i.column for i in v.issues}
    for key in cat.keys:
        try:
            g, sid = ss.locate(key)
            if not 0 <= sid < g.count():
                raise FormatError(f"container {g.label} has ids 0..{g.count() - 1}")
        except FormatError as e:
            v.issues.append(Issue("error", "unknown-id", "", key, f"unknown id {key}: {e}"))
            continue
        for lang in cat.languages:
            text = cat.values[key].get(lang)
            if text is None or lang in unknown:
                continue
            hits = [i for gg, i in ss.find_lang(lang) if gg is g]
            if not hits:
                continue
            li = hits[0]
            col = ss.column(g, g.langs[li])
            if g.resolve(li, sid) == text and g.status(li, sid) != "broken":
                continue
            v.cells += 1
            try:
                new = encode_text(text)
            except FormatError as e:
                v.issues.append(Issue("error", "encoding", col, key, str(e)))
                continue
            old_raw = g.container.languages[li][sid]
            if len(new) > len(old_raw):
                v.issues.append(Issue("info", "grew", col, key, f"entry grows by {len(new) - len(old_raw)} bytes"))
            if max_chars is not None and len(text) > max_chars:
                v.issues.append(Issue("error", "length", col, key, f"{len(text)} characters, limit {max_chars}"))
            have = placeholders(g.resolve(li, sid)) or placeholders(g.resolve(0, sid))
            got = placeholders(text)
            if have != got:
                lost, added = sorted((have - got).elements()), sorted((got - have).elements())
                v.issues.append(Issue("error", "placeholder", col, key,
                                      "placeholders differ" + (f", missing {' '.join(lost)}" if lost else "") + (f", unexpected {' '.join(added)}" if added else "")))
            font = _cell_font(fonts, ss, g, g.langs[li])
            if font is not None:
                miss = missing_chars(text, font)
                if miss:
                    v.issues.append(Issue("error", "glyph", col, key, "not in the font: " + " ".join(f"{ch}(U+{ord(ch):04X})" for ch in miss)))
    return v


def missing_languages(ss: StringSet, cat: sf.Catalog) -> list[str]:
    """Language columns of the image that the import has no text for at all."""
    given = {l for l in cat.languages if any(cat.values[k].get(l) is not None for k in cat.keys)}
    return [ss.column(g, lang) for g in ss.groups for lang in g.langs if lang not in given and ss.column(g, lang) not in given]


def coverage(ss: StringSet, fonts: dict[str, Font] | None = None) -> list[dict]:
    """Per language column: ids with the reference text, own text, aliases, empties, and glyph-missing texts."""
    fonts = fonts or {}
    rows = []
    for g in ss.groups:
        for li, lang in enumerate(g.langs):
            font = _cell_font(fonts, ss, g, lang)
            own = alias = empty = bad = broken = 0
            lost: set[str] = set()
            for sid in range(g.count()):
                st = g.status(li, sid)
                own += st == "literal"
                alias += st.startswith("alias")
                empty += st == "empty"
                broken += st == "broken"
                if font is not None and st == "literal":
                    m = missing_chars(g.resolve(li, sid), font)
                    bad += bool(m)
                    lost.update(m)
            need = sum(1 for sid in range(g.count()) if g.resolve(0, sid))
            rows.append({"language": ss.column(g, lang), "ids": g.count(), "with_reference_text": need, "own": own, "alias": alias,
                         "empty": empty, "broken": broken, "font": font is not None,
                         "glyph_missing_texts": bad if font is not None else None, "missing_chars": "".join(sorted(lost))[:40]})
    return rows


def parse_font_specs(specs: list[str] | None, img) -> dict[str, Font]:
    out = {}
    for s in specs or []:
        lang, eq, spec = s.partition("=")
        if not eq:
            raise FormatError(f"--font wants LANG=PATH or LANG=PARTITION, got {s!r}")
        out[lang] = font_for(spec, img)
    return out


# ---- shortening candidates and priority lists (used by `image/langcost.py`; text is never rewritten on its own) ----

TRAILING = " .:;!?…。！？："
ABBREV = re.compile(r"(?<![^\W\d_])[^\W\d_]{2,}\.(?=\s|$)")


def abbreviation_vocab(ss: StringSet, g: Group, li: int) -> set[str]:
    """Abbreviations (`Bright.`) that the stock texts of one language already use."""
    out: set[str] = set()
    for sid in range(g.count()):
        out.update(ABBREV.findall(g.resolve(li, sid)))
    return out


def shorten_candidates(text: str, vocab: set[str] = frozenset()) -> list[tuple[str, str]]:
    """(kind, shorter text) suggestions for `text`: drop trailing punctuation or spaces, collapse spaces, and replace a word
    by an abbreviation the same language already uses. Placeholders are always preserved. Suggestions only."""
    found: list[tuple[str, str]] = []
    t = text.rstrip(TRAILING)
    if t and t != text:
        found.append(("drop-trailing-punctuation", t))
    t = re.sub(r" {2,}", " ", text)
    if t != text:
        found.append(("collapse-spaces", t))
    for word in sorted(set(re.findall(r"[^\W\d_]{5,}", text)), key=len, reverse=True):
        for ab in sorted(vocab, key=len):
            if len(ab) < len(word) and word.startswith(ab[:-1]):
                found.append((f"abbreviation {word}->{ab}", text.replace(word, ab)))
                break
    return [(k, s) for k, s in found if s and placeholders(s) == placeholders(text)]


def parse_priority(text: str) -> list[tuple[str, str | None]]:
    """Priority list, most important first: one `KEY` (every language of that id) or `KEY LANG` per line; `#` comments."""
    out = []
    for line in text.splitlines():
        parts = line.split("#", 1)[0].replace(",", " ").split()
        if parts:
            out.append((parts[0], parts[1] if len(parts) > 1 else None))
    return out
