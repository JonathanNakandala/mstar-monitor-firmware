"""Where the menu text of an image comes from, for the OSD renderer.

* Dell style [C]: UTF-16 strings in `mst-strings` (0820) partitions, drawn with the tNoF fonts of the image. Which font the
  monitor uses for which language is not known [U], so the font whose code map covers most of a language's text is tried
  first and the other fonts of the same cell size fill the gaps (a character in no font is drawn as a red box).
* KTC / Cooler Master / Dough style [C]: language tables in the application, one blob per language and menu page, glyph
  indices into the 12x18 store (`menutext`). A language is a column (record position) of the tables; the labels are the
  guesses of `menutext` [I].
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from mstarfw.codecs.resources import Font
from mstarfw.core import containers
from mstarfw.core.errors import FormatError
from mstarfw.formats import cjkmap, fontmap, menutext
from mstarfw.formats import langpack as lp
from mstarfw.formats.fontformats import code_map
from mstarfw.formats.osdrender import Chain, Face, PropFace, Row, TnofFace
from mstarfw.formats.stringset import StringSet
from mstarfw.image import leftout
from mstarfw.image.model import FirmwareImage


@dataclass
class Language:
    key: str  # file-name safe, unique per source: "en", "0820_de", "col03_ko"
    title: str
    rows: list[Row]


@dataclass
class OsdSource:
    kind: str  # "dell" | "prop"
    languages: list[Language]
    fonts: dict[str, Font] = field(default_factory=dict)
    prop: menutext.PropFont | None = None
    cmap: cjkmap.CjkMap | None = None  # discovered Unicode of the glyph store: text typed as Unicode can be drawn with it
    lang_font: dict[str, tuple[str, Font]] = field(default_factory=dict)  # language -> (name, font): `font map` discovery, --font wins
    left_out: list[leftout.Area] = field(default_factory=list)  # what was not read of the file
    base: int = menutext.BASE  # run-time address of the application's first byte

    def chain(self, rows: list[Row], lang: str | None = None) -> Chain:
        """The face chain for `rows`: the single proportional store, or the tNoF fonts of the image. The font discovered for
        `lang` (or named with --font) comes first; the others of the same cell size follow, ranked by coverage of the text."""
        if self.prop is not None:
            return Chain([PropFace(self.prop, self.cmap)])
        wanted = {ord(c) for r in rows for c in r.text if c >= " "}
        cover = {n: len(wanted & code_map(f).keys()) for n, f in self.fonts.items()}
        ranked = sorted(self.fonts, key=lambda n: (-cover[n], -len(self.fonts[n].glyphs), n))
        chosen = self.lang_font.get(lang or "") or self.lang_font.get((lang or "").split("_", 1)[-1])
        if chosen is not None:
            faces = [TnofFace(chosen[1], chosen[0])]
            first = chosen[1]
        else:
            faces, first = [], self.fonts[ranked[0]]
        same = [n for n in ranked if (self.fonts[n].width, self.fonts[n].height) == (first.width, first.height)]
        return Chain(faces + [TnofFace(self.fonts[n], n) for n in same if not faces or self.fonts[n] is not first])

    def select(self, lang: str | None) -> list[Language]:
        """Languages named by `lang` (key, label, 1-based position or a comma list); all of them when None or 'all'."""
        if not lang or lang == "all":
            return list(self.languages)
        out: list[Language] = []
        for want in (w.strip() for w in lang.split(",") if w.strip()):
            hits = [l for l in self.languages if want in (l.key, l.title) or l.key.split("_", 1)[-1] == want or l.title.split(" ")[0] == want]
            if not hits and want.isdigit() and 0 < int(want) <= len(self.languages):
                hits = [self.languages[int(want) - 1]]
            if not hits:
                raise FormatError(f"no language {want!r}; known: {', '.join(l.key for l in self.languages)}")
            out += [h for h in hits if h not in out]
        return out


def _dell(img: FirmwareImage, path: Path, member: str | None, specs: list[str] | None = None) -> OsdSource:
    ss = StringSet.load(path, member=member)
    fonts = {p.label(): f for p in img.parts if p.kind == "tnof-font" and (f := Font.parse(p.content)).glyphs}
    if not fonts:
        raise FormatError("the image has string containers but no font with glyphs")
    langs = []
    for g in ss.groups:
        for li, name in enumerate(g.langs):
            rows = [Row(str(sid), t) for sid in range(g.count()) if (t := g.resolve(li, sid)).strip("\0 ")]
            langs.append(Language(f"{g.label}_{name}" if ss.multi else name, f"{name} ({g.label})", rows))
    lang_font = {k: (v.partition, fonts[v.partition]) for k, v in fontmap.fonts_for_languages(img).items() if v.partition in fonts and v.tag != "[U]"}
    for spec in specs or []:  # --font LANG=PATH|PARTITION beats the discovery
        lang, eq, what = spec.partition("=")
        if not eq:
            raise FormatError(f"--font wants LANG=PATH or LANG=PARTITION, got {spec!r}")
        lang_font[lang] = (what, lp.font_for(what, img))
    return OsdSource("dell", langs, fonts, lang_font=lang_font)


def _prop(app: bytes, base: int = menutext.BASE) -> OsdSource | None:
    d = menutext.decode_tables(app, base)
    if d["font"] is None or not d["tables"]:
        return None
    ncol = max(len(t["languages"]) for t in d["tables"])
    langs = []
    for col in range(ncol):
        rows, labels = [], []
        for t in d["tables"]:
            ents = [e for e in t["languages"] if e["index"] == col]
            if not ents:
                continue
            labels.append(ents[0]["language"])
            for i, glyphs in enumerate(ents[0]["glyphs"]):
                if glyphs:
                    rows.append(Row(f"{t['record_at']:x}:{i}", ents[0]["unicode"][i], list(glyphs)))
        label = max(set(labels), key=lambda x: (labels.count(x), x))
        langs.append(Language(f"col{col:02d}_{label}", f"{label} (column {col})", rows))
    return OsdSource("prop", langs, prop=d["font"], cmap=cjkmap.for_font(d["font"]))


def load_source(path: Path, member: str | None = None, fonts: list[str] | None = None) -> OsdSource:
    """The renderable menu text of a firmware image; FormatError when it has none. `fonts`: --font LANG=PATH|PARTITION."""
    img = FirmwareImage.read(path, member)  # without 0827 of KTC and its relatives: it is not the menu text they show
    base = containers.app_base(img.desc)
    held = [*leftout.of_image(img), *leftout.closed_parts(img)]
    if any(p.kind == "mst-strings" for p in img.parts):
        return replace(_dell(img, path, member, fonts), left_out=held, base=base)
    src = _prop(leftout.blank(img.app.content, held), base) if img.app is not None else None
    if src is not None:
        src = replace(src, left_out=held, base=base)
    if src is None:
        raise FormatError("no menu text found: no string container and no KTC-style language tables in the application [U]")
    return src


def face_note(chain: Chain) -> str:
    f: Face = chain.faces[0]
    return f"tNoF fonts {', '.join(x.name for x in chain.faces)}" if isinstance(f, TnofFace) else "12x18 proportional glyph store"
