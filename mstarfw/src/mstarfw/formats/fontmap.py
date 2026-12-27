"""Which font draws which language, discovered from the image instead of typed by hand (`mstarfw font map`).

Two independent pieces of evidence per language:

* coverage [C]: the share of the language's strings (and of their distinct characters) that each font partition of the
  image can draw, from the fonts' own code blocks and the strings' own text;
* the firmware's rule [C for the UP2718Q application, read from code]: the application keeps a table of font
  sets, three `{slot, font partition}` entries of 4 bytes each (`03 00 10 01 | 04 00 11 01 | 05 00 12 01` is set 0 =
  0110, 0111, 0112; set 1 = 0120, 0121, 0122). `font_set_load(n)` (label 0x281cd3) loads set n, and the language setter
  `osd_language_fonts_apply` (label 0x282997; run time minus 0x3800 = label) loads set 1 when the OSD language index
  is 6 (the Dell zh column) and set 0 otherwise. The table is found in the image by its shape (slots 3, 4, 5 and ids
  that are font partitions), not by address.

The font of a language is the one with the best coverage; ties go to the font with the most glyphs (the full text
font, slot 5) and then to the lower partition id. When the set table is present the result is cross-checked against the
firmware rule and the evidence tag says which agree. Families whose text lives elsewhere (KTC, GP27U, Dough: glyph-index
blobs; LG: no string container in the scaler image) get an inventory of their fonts instead of a language map.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from importlib import resources

from mstarfw.codecs.resources import Font
from mstarfw.formats import menutext
from mstarfw.formats.fontformats import code_map
from mstarfw.image.model import FirmwareImage

CREDIBLE_PCT = 80.0  # a discovered font is only a default when it draws at least this share of the language's own characters
DELL_SET1_LANGUAGE_INDEX = 6  # osd_language_fonts_apply: language 6 (zh in the 8-language container) loads font set 1
CACHE_NAME = "font_language_map.json"


@dataclass
class LangFont:
    language: str
    partition: str | None  # chosen font partition, e.g. "0112"
    font_set: int | None  # firmware font set it belongs to (None: no set table found)
    coverage_pct: float  # distinct characters of the language that the chosen font can draw
    cells_pct: float  # strings (non-empty literal cells) fully drawable with the chosen font
    missing: str  # characters of the language's text that the chosen font lacks
    alternatives: list[tuple[str, float]] = field(default_factory=list)  # (partition, coverage_pct) of the other fonts
    evidence: str = ""
    tag: str = "[U]"

    def as_dict(self) -> dict:
        return {"language": self.language, "partition": self.partition, "font_set": self.font_set,
                "coverage_pct": self.coverage_pct, "cells_pct": self.cells_pct, "missing": self.missing,
                "alternatives": [{"partition": p, "coverage_pct": c} for p, c in self.alternatives],
                "evidence": self.evidence, "tag": self.tag}


def image_fonts(img: FirmwareImage) -> dict[str, Font]:
    """Every readable tNoF font partition with glyphs, by partition id."""
    out: dict[str, Font] = {}
    for p in img.parts:
        if p.kind == "tnof-font" and not p.opaque and p.content is not None:
            try:
                f = Font.parse(p.content)
            except Exception:  # a broken font is simply not a candidate
                continue
            if f.glyphs:
                out[p.label()] = f
    return out


def font_sets(img: FirmwareImage) -> dict[int, dict[int, str]]:
    """{set number: {slot: partition id}} found in the application by shape: runs of `{u16 slot, u16 font partition}`
    entries with slots 3, 4, 5 whose partitions exist in the image as fonts. Set numbers follow the table order [C]."""
    if img.app is None or img.app.content is None:
        return {}
    app = img.app.content
    fonts = {p.ident for p in img.parts if p.kind == "tnof-font"}
    sets: dict[int, dict[int, str]] = {}
    i, n = 0, len(app) - 12
    while i <= n:
        ents = struct.unpack_from("<6H", app, i)
        if ents[0::2] == (3, 4, 5) and all(e in fonts for e in ents[1::2]):
            sets[len(sets)] = {s: f"{e:04x}" for s, e in zip((3, 4, 5), ents[1::2])}
            i += 12
            continue
        i += 4
    return sets


def _texts(img: FirmwareImage) -> dict[str, list[str]]:
    from mstarfw.formats.langpack import string_set_of

    ss = string_set_of(img)
    out: dict[str, list[str]] = {}
    for g in ss.groups:
        for li, name in enumerate(g.langs):
            for sid in range(g.count()):
                if g.status(li, sid) == "literal":
                    t = g.resolve(li, sid)
                    if t.strip("\0 "):
                        out.setdefault(name, []).append(t)
    return out


def _cover(texts: list[str], codes: set[int]) -> tuple[float, float, str]:
    wanted = {ord(c) for t in texts for c in t if c >= " "}
    miss = {c for c in wanted if c not in codes}
    full = sum(1 for t in texts if all(ord(c) in codes for c in t if c >= " "))
    return (100.0 * (len(wanted) - len(miss)) / len(wanted) if wanted else 100.0,
            100.0 * full / len(texts) if texts else 100.0, "".join(map(chr, sorted(miss))))


def fonts_for_languages(img: FirmwareImage) -> dict[str, LangFont]:
    """language -> `LangFont` for an image with string containers; {} when the image keeps its text elsewhere."""
    try:
        texts = _texts(img)
    except Exception:  # no string container: nothing to map
        return {}
    fonts = image_fonts(img)
    if not fonts:
        return {}
    codes = {n: set(code_map(f)) for n, f in fonts.items()}
    sets = font_sets(img)
    owner = {p: s for s, slots in sets.items() for p in slots.values()}
    langs = list(texts)
    out: dict[str, LangFont] = {}
    for li, lang in enumerate(langs):
        rows = {n: _cover(texts[lang], codes[n]) for n in fonts}
        rank = sorted(fonts, key=lambda n: (-rows[n][1], -rows[n][0], -len(fonts[n].glyphs), n))
        best = rank[0]
        pc, cells, miss = rows[best]
        want_set = (1 if li == DELL_SET1_LANGUAGE_INDEX else 0) if sets else None
        if sets:
            # the firmware loads one set per language: choose inside that set, which is what the monitor can draw
            inside = [n for n in rank if owner.get(n) == want_set]
            if inside and (rows[inside[0]][1], rows[inside[0]][0]) >= (rows[best][1] - 5.0, rows[best][0] - 5.0):
                best_in = inside[0]
                agree = best_in == best or owner.get(best) == want_set
                best = best_in
                pc, cells, miss = rows[best]
                ev = (f"coverage {pc:.1f}% of characters, {cells:.1f}% of strings; firmware loads font set {want_set} for language "
                      f"index {li} (osd_language_fonts_apply label 0x282997, set table in the application)"
                      + ("" if agree else "; the best-covering font is in the other set"))
                tag = "[C]" if agree else "[I]"
            else:
                ev = f"coverage {pc:.1f}% of characters; the font set the firmware loads (set {want_set}) covers clearly less"
                tag = "[I]"
        else:
            ev = f"coverage {pc:.1f}% of characters, {cells:.1f}% of strings; no font-set table found, coverage only"
            tag = "[I]"
        if pc < CREDIBLE_PCT:  # the language's own stock text is mostly undrawable: the fonts are not for this text, do not guess
            ev, tag = f"no font draws this language's own text (best {best} at {pc:.1f}% of characters); not usable as a default", "[U]"
        out[lang] = LangFont(lang, best, owner.get(best), round(pc, 1), round(cells, 1), miss,
                             [(n, round(rows[n][0], 1)) for n in rank if n != best], ev, tag)
    return out


def font_specs(img: FirmwareImage, explicit: dict[str, Font] | None = None) -> dict[str, Font]:
    """`{language: Font}` for glyph checks: the discovered fonts, with `explicit` (the user's --font) winning per language."""
    fonts = image_fonts(img)
    out = {lang: fonts[lf.partition] for lang, lf in fonts_for_languages(img).items() if lf.partition in fonts and lf.tag != "[U]"}
    out.update(explicit or {})
    return out


def inventory(img: FirmwareImage) -> list[dict]:
    """What each font partition can draw: size, glyphs and script ranges (for images without a language map)."""
    rows = []
    for n, f in image_fonts(img).items():
        cm = set(code_map(f))
        k = lambda lo, hi: sum(1 for c in cm if lo <= c < hi)  # noqa: E731
        r = {"partition": n, "cell": f"{f.width}x{f.height}", "bpp": f.bpp, "glyphs": len(f.glyphs), "latin": k(0x20, 0x250),
             "cyrillic": k(0x400, 0x530), "han": k(0x4E00, 0xA000), "kana": k(0x3040, 0x3100), "hangul": k(0xAC00, 0xD7B0)}
        r["likely"] = _likely(r, cm)
        rows.append(r)
    return rows


def _likely(r: dict, cm: set[int]) -> str:
    """The script a font looks built for, from its code blocks [I] (the simplified marker is U+8BED, the traditional U+8A9E)."""
    if r["hangul"] > 50:
        return "Korean"
    if r["kana"] > 50:
        return "Japanese"
    if r["han"] > 100:
        return "Chinese (simplified)" if 0x8BED in cm and 0x8A9E not in cm else "Chinese (traditional)" if 0x8A9E in cm and 0x8BED not in cm else "Chinese"
    base = "Cyrillic + Latin" if r["cyrillic"] > 40 else "Latin"
    return base + (" + a few Han" if 0 < r["han"] < 100 else "")


def cache_entry(family: str, firmware: str, img: FirmwareImage) -> dict:
    """One record of `data/font_language_map.json`: what discovery found for an image (language map or font inventory)."""
    langs = fonts_for_languages(img)
    return {"family": family, "firmware": firmware, "font_sets": {str(k): {str(s): p for s, p in v.items()} for k, v in font_sets(img).items()},
            "languages": {k: v.as_dict() for k, v in langs.items()}, "fonts": inventory(img),
            "glyph_store": bool(img.app is not None and img.app.content is not None and menutext.find_prop_font(img.app.content))}


def load_cache() -> dict:
    """The cached discoveries (`data/font_language_map.json`): a record of what was found, never read to decide anything."""
    return json.loads(resources.files("mstarfw").joinpath("data", CACHE_NAME).read_text(encoding="utf-8"))
