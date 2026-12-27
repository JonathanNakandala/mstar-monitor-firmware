"""The string model: all languages of a string container set together (aliases, groups, edits, checks).

Container facts used here [C] unless tagged: a string container holds N languages with the same number of ids; a
string is UTF-16LE with one NUL terminator; an entry of exactly four bytes `08 00 LL 00` means "same text as language
LL" (stock Dell: 912 of them point to English, 34 to Spanish, 10 to Chinese, 4 to French), which is how an untranslated
string is stored. Language order of the 8-language Dell container: en es fr de pt ru zh ja [I: read from the texts].
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from mstarfw.image import access, leftout
from mstarfw.core import containers
from mstarfw.core.errors import FormatError
from mstarfw.codecs.resources import MST, Font, StringContainer, detect
from mstarfw.formats import stringformats as sf
from mstarfw.image import identify as ident_mod
from mstarfw.image.leftout import Area

DELL_LANGUAGES = ("en", "es", "fr", "de", "pt", "ru", "zh", "ja")
ALIAS_TAG = b"\x08\x00"


# ---- the model ---------------------------------------------------------------------------------------------


def lang_names(n: int, override: list[str] | None = None) -> list[str]:
    if override:
        if len(override) != n:
            raise FormatError(f"--languages gives {len(override)} names, the container has {n} languages")
        return list(override)
    return list(DELL_LANGUAGES) if n == len(DELL_LANGUAGES) else [f"lang{i}" for i in range(n)]


def entry_kind(raw: bytes, nlang: int) -> tuple[str, int | None]:
    """('alias', target) | ('literal', None) | ('empty', None) | ('broken', None)."""
    if len(raw) == 4 and raw[:2] == ALIAS_TAG and raw[3] == 0:
        return ("alias", raw[2]) if raw[2] < nlang else ("broken", None)
    if len(raw) % 2:
        return "broken", None
    try:
        t = raw.decode("utf-16le")
    except UnicodeDecodeError:
        return "broken", None
    return ("empty", None) if t.rstrip("\0") == "" else ("literal", None)


def encode_text(text: str) -> bytes:
    """UTF-16LE plus one NUL terminator. Raises FormatError for text the container cannot hold."""
    if "\0" in text:
        raise FormatError("text contains a NUL character")
    if text[:1] == "\b":
        raise FormatError("text starting with a backspace would be read as a language alias")
    try:
        return (text + "\0").encode("utf-16le")
    except UnicodeEncodeError as e:
        raise FormatError(f"text is not valid Unicode ({e.reason})") from e


@dataclass
class Group:
    """One string container of an image with its language names."""

    label: str
    container: StringContainer
    langs: list[str]

    def count(self) -> int:
        return min((len(l) for l in self.container.languages), default=0)  # the ids every language has

    def resolve(self, li: int, sid: int, depth: int = 0) -> str:
        raw = self.container.languages[li][sid]
        kind, tgt = entry_kind(raw, len(self.langs))
        if kind == "alias" and depth < 8:
            return self.resolve(tgt, sid, depth + 1)
        if kind == "broken":
            return raw.decode("utf-16le", "replace").rstrip("\0")
        return raw.decode("utf-16le").rstrip("\0")

    def status(self, li: int, sid: int) -> str:
        kind, tgt = entry_kind(self.container.languages[li][sid], len(self.langs))
        return f"alias:{self.langs[tgt]}" if kind == "alias" else kind


@dataclass
class StringSet:
    """All string containers of one source (a container file, or every `mst-strings` partition of an image)."""

    groups: list[Group]
    source: str = ""
    sizes: dict[str, int] = field(default_factory=dict)  # original serialised size per group
    left_out: list[Area] | None = None  # closed partitions of the image; None for a container file

    @classmethod
    def load(cls, path: Path, languages: list[str] | None = None, member: str | None = None, view: bool = False) -> "StringSet":
        """`view`: for a command that only reads; it also gets partition 0827 of the listed files where it holds menu texts."""
        data, left_out = path.read_bytes(), None
        if data[:4] == MST:
            parts = {path.stem: data}
        else:
            blob = ident_mod.read_firmware(path, member)
            img = (access.view_parsed if view else access.close_parsed)(containers.parse_image(blob), blob)
            left_out = leftout.of_parsed(img)
            parts = {}
            for ident, p in img.partitions.items():
                if p.opaque_reason or p.content is None and p.raw is None:
                    continue
                content = p.content if p.compressed else p.raw
                if content and detect(content) == "mst-strings":
                    parts[f"{ident:04x}"] = content
        groups = []
        for label, content in parts.items():
            c = StringContainer.parse(content)
            groups.append(Group(label, c, lang_names(len(c.languages), languages)))
        if not groups:
            raise FormatError("no string container found (KTC, Cooler Master and Dough images keep their text in the application: try `mstarfw app-strings list`)")
        return cls(groups, str(path), {g.label: len(parts[g.label]) for g in groups}, left_out)

    # columns and keys
    @property
    def multi(self) -> bool:
        return len(self.groups) > 1

    def column(self, g: Group, lang: str) -> str:
        return f"{g.label}/{lang}" if self.multi else lang

    def key(self, g: Group, sid: int) -> str:
        return f"{g.label}:{sid}" if self.multi else str(sid)

    def columns(self) -> list[str]:
        return [self.column(g, lang) for g in self.groups for lang in g.langs]

    def locate(self, key: str) -> tuple[Group, int]:
        label, _, sid = key.rpartition(":")
        try:
            n = int(sid)
        except ValueError:
            raise FormatError(f"bad string id {key!r}") from None
        if not label:
            if self.multi:
                raise FormatError(f"this source has several containers ({', '.join(g.label for g in self.groups)}): use <container>:<id>")
            return self.groups[0], n
        for g in self.groups:
            if g.label == label:
                return g, n
        raise FormatError(f"no container {label!r}")

    def find_lang(self, name: str) -> list[tuple[Group, int]]:
        """(group, language index) for a column name, or for a bare language name in every group that has it."""
        hits = [(g, i) for g in self.groups for i, lang in enumerate(g.langs) if name in (lang, self.column(g, lang))]
        if not hits:
            raise FormatError(f"unknown language {name!r}; known: {', '.join(self.columns())}")
        return hits

    # catalogue
    def catalog(self, inherit: bool = False, reference: str | None = None) -> sf.Catalog:
        cols = self.columns()
        ref = reference or self.groups[0].langs[0]
        cat = sf.Catalog(cols, source=self.column(self.groups[0], ref) if not self.multi else cols[0])
        for g in self.groups:
            ri = g.langs.index(ref) if ref in g.langs else 0
            for sid in range(g.count()):
                k = self.key(g, sid)
                cat.keys.append(k)
                cat.values[k] = {}
                cat.reference[k] = g.resolve(ri, sid)
                for li, lang in enumerate(g.langs):
                    st = g.status(li, sid)
                    col = self.column(g, lang)
                    if st.startswith("alias") and not inherit:
                        cat.values[k][col] = None
                    elif st == "broken":
                        cat.values[k][col] = None
                    else:
                        cat.values[k][col] = g.resolve(li, sid)
        return cat

    def serialise(self) -> dict[str, bytes]:
        out = {}
        for g in self.groups:
            data = g.container.serialise()
            if StringContainer.parse(data).serialise() != data:  # re-parse and re-serialise, as for every output
                raise FormatError(f"container {g.label} does not re-serialise")
            out[g.label] = data
        return out

    # checks
    def check(self, fonts: dict[str, Font] | None = None, max_chars: int | None = None) -> list[dict]:
        issues: list[dict] = []

        def add(sev, g, lang, sid, msg):
            issues.append({"severity": sev, "container": g.label, "language": lang, "id": sid, "message": msg})

        for g in self.groups:
            counts = {len(l) for l in g.container.languages}
            if len(counts) > 1:
                add("error", g, None, None, f"languages have different string counts: {[len(l) for l in g.container.languages]}")
            n = min(counts) if counts else 0
            for li, lang in enumerate(g.langs):
                font = (fonts or {}).get(lang) or (fonts or {}).get(self.column(g, lang))
                for sid in range(min(n, len(g.container.languages[li]))):
                    raw = g.container.languages[li][sid]
                    kind, tgt = entry_kind(raw, len(g.langs))
                    if kind == "broken":
                        add("error", g, lang, sid, f"entry is neither text nor a valid alias: {raw[:12].hex()}")
                        continue
                    if kind == "literal" and not raw.endswith(b"\0\0"):
                        add("warning", g, lang, sid, "text is not NUL terminated")
                    if kind == "alias":
                        if g.container.languages[tgt][sid][:2] == ALIAS_TAG and entry_kind(g.container.languages[tgt][sid], len(g.langs))[0] == "alias":
                            add("info", g, lang, sid, f"alias to {g.langs[tgt]}, which is itself an alias (resolved by the same chain)")
                        continue
                    ref = g.resolve(0, sid)
                    if kind == "empty" and ref and sid:
                        add("warning", g, lang, sid, "empty, but the first language has text: missing translation")
                    text = g.resolve(li, sid)
                    if max_chars is not None and len(text) > max_chars:
                        add("warning", g, lang, sid, f"{len(text)} characters, limit {max_chars}")
                    if font is not None:
                        miss = sorted({ch for ch in text if ord(ch) >= 0x20 and font.index(ord(ch)) is None})
                        if miss:
                            add("warning", g, lang, sid, "not in the font: " + " ".join(f"{ch}(U+{ord(ch):04X})" for ch in miss))
        return issues

    def missing(self) -> dict[str, dict[str, list[int]]]:
        """Per container and language: ids with no text of their own (alias or empty) where the first language has text."""
        out: dict[str, dict[str, list[int]]] = {}
        for g in self.groups:
            out[g.label] = {}
            for li, lang in enumerate(g.langs):
                if li == 0:
                    continue
                out[g.label][lang] = [sid for sid in range(g.count())
                                      if g.status(li, sid) != "literal" and g.resolve(0, sid)]
        return out

    # update
    def apply(self, cat: sf.Catalog, max_chars: int | None = None, fonts: dict[str, Font] | None = None) -> dict:
        """Apply a catalogue. Only cells whose text differs from the current (resolved) text are written."""
        rep: dict = {"changed": [], "unchanged": 0, "ignored_blank": 0, "unknown_ids": [], "unknown_languages": [],
                     "encoding_problems": [], "warnings": list(cat.warnings), "grew": [], "container_size": {}}
        for lang in cat.languages:
            try:
                self.find_lang(lang)
            except FormatError:
                rep["unknown_languages"].append(lang)
        for key in cat.keys:
            try:
                g, sid = self.locate(key)
            except FormatError as e:
                rep["unknown_ids"].append({"id": key, "why": str(e)})
                continue
            if not 0 <= sid < g.count():
                rep["unknown_ids"].append({"id": key, "why": f"container {g.label} has ids 0..{g.count() - 1}"})
                continue
            for lang in cat.languages:
                if lang in rep["unknown_languages"]:
                    continue
                text = cat.values[key].get(lang)
                if text is None:
                    rep["ignored_blank"] += 1
                    continue
                hits = [(gg, i) for gg, i in self.find_lang(lang) if gg is g]
                if not hits:
                    continue
                li = hits[0][1]
                if g.resolve(li, sid) == text and g.status(li, sid) != "broken":
                    rep["unchanged"] += 1
                    continue
                try:
                    new = encode_text(text)
                except FormatError as e:
                    rep["encoding_problems"].append({"id": key, "language": lang, "why": str(e)})
                    continue
                font = (fonts or {}).get(lang)
                if font is not None:
                    miss = sorted({ch for ch in text if ord(ch) >= 0x20 and font.index(ord(ch)) is None})
                    if miss:
                        rep["warnings"].append(f"id {key} {lang}: characters not in the font: {''.join(miss)}")
                if max_chars is not None and len(text) > max_chars:
                    rep["encoding_problems"].append({"id": key, "language": lang, "why": f"{len(text)} characters exceeds the limit {max_chars}"})
                    continue
                old = g.container.languages[li][sid]
                was = g.resolve(li, sid)
                g.container.languages[li][sid] = new
                rep["changed"].append({"id": key, "language": lang, "from": was,
                                       "to": text})
                if len(new) > len(old):
                    rep["grew"].append({"id": key, "language": lang, "bytes": len(new) - len(old)})
        for g in self.groups:
            rep["container_size"][g.label] = {"before": self.sizes.get(g.label), "after": len(g.container.serialise())}
        return rep
