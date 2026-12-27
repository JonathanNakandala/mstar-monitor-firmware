"""Unicode for the glyphs of the KTC / Cooler Master 12x18 menu glyph store (read side; pure Python, no Pillow or numpy).

The menu text of these firmwares is glyph indices; only the Latin page was known (`menutext.PAGE0`, read by eye). The
code points of the CJK glyphs were *discovered* from the image itself (`cjkdiscover`: picture matching against reference
fonts, plus text evidence from the Dell image's zh / ja strings) and recorded in `data/cjkmap.json`. That file is a
discovered artefact, not a table copied from anywhere: every entry carries its confidence, method and score, the rest
stay unmapped, and the file is looked up by the glyph store's own fingerprint. A store with another glyph order (another
firmware revision) is still served through the bitmap hash of each glyph (identical picture, same character).

Tags: `[C]` two independent sources agree (picture and text, or the by-eye Latin letter and the picture); `[I]` one source
above a threshold; glyphs with no entry are unmapped and print as `{glyph:0xNNN}`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib import resources

from mstarfw.formats import menutext

DATA_NAME = "cjkmap.json"
SCHEMA = "mstarfw.cjkmap/1"


def bitmap_key(font: menutext.PropFont, i: int) -> bytes:
    hdr, rows = font.glyph(i)
    return hdr.to_bytes(2, "little") + b"".join(v.to_bytes(2, "little") for v in rows)


def bitmap_hash(font: menutext.PropFont, i: int) -> str:
    return hashlib.sha256(bitmap_key(font, i)).hexdigest()[:12]


def store_fingerprint(font: menutext.PropFont) -> str:
    h = hashlib.sha256(str(font.count).encode())
    for i in range(font.count):
        h.update(bitmap_key(font, i))
    return h.hexdigest()


@dataclass(frozen=True)
class Entry:
    cp: int
    conf: str
    method: str
    score: float = 0.0


class CjkMap:
    """glyph index -> `Entry` for one glyph store (Latin page 0 included)."""

    def __init__(self, entries: dict[int, Entry], firmware: str, how: str) -> None:
        self.entries, self.firmware, self.how = entries, firmware, how  # how: "fingerprint" | "bitmap hash"
        self._rev: dict[int, int] | None = None

    def char(self, glyph: int) -> str | None:
        e = self.entries.get(glyph)
        return chr(e.cp) if e else menutext.PAGE0.get(glyph)

    def text(self, glyphs: list[int], fold: bool = False) -> str:
        """Unicode text of a glyph string; glyphs with no code point stay `{glyph:0xNNN}`."""
        out = []
        for g in glyphs:
            c = self.char(g)
            out.append(menutext.to_text([g], fold=True) if fold and g in menutext._FOLD else (c if c is not None else "{glyph:%#x}" % g))
        return "".join(out)

    def reverse(self) -> dict[int, int]:
        """code point -> glyph index (best confidence, then lowest index); used to draw text typed as Unicode."""
        if self._rev is None:
            best: dict[int, tuple[int, int]] = {}
            for g in sorted(self.entries):
                e = self.entries[g]
                key = (0 if e.conf == "[C]" else 1, g)
                if e.cp not in best or key < best[e.cp]:
                    best[e.cp] = key
            self._rev = {cp: k[1] for cp, k in best.items()}
            for g, c in menutext.PAGE0.items():  # the by-eye Latin letters always stay available
                self._rev.setdefault(ord(c), g)
        return self._rev

    def coverage(self, used: set[int]) -> dict:
        """How many of the glyphs that the menu text uses have a code point, by confidence."""
        u = {g for g in used if g != 0}
        have = {g for g in u if self.char(g) is not None}
        c = sum(1 for g in have if g in self.entries and self.entries[g].conf == "[C]")
        return {"used": len(u), "mapped": len(have), "confirmed": c, "inferred": len(have) - c, "unmapped": len(u) - len(have),
                "percent": round(100.0 * len(have) / len(u), 1) if u else 100.0}


def load_data() -> dict:
    """The shipped discoveries; an empty document when the file is absent (the discovery itself runs without it)."""
    try:
        return json.loads(resources.files("mstarfw").joinpath("data", DATA_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema": SCHEMA, "stores": []}


def entries_of(store: dict) -> dict[int, Entry]:
    out: dict[int, Entry] = {}
    for key in ("latin", "map"):
        for g, v in store.get(key, {}).items():
            out[int(g, 16)] = Entry(v["cp"], v["conf"], v["method"], v.get("score", 0.0))
    return out


def for_font(font: menutext.PropFont | None, data: dict | None = None) -> CjkMap | None:
    """The map of a glyph store: by fingerprint when the store is one we discovered, else by per-glyph bitmap hash; None
    when no glyph of the store is known (then only `menutext.PAGE0` applies)."""
    if font is None:
        return None
    data = data or load_data()
    fp = store_fingerprint(font)
    for s in data["stores"]:
        if s["fingerprint"] == fp:
            return CjkMap(entries_of(s), s["firmware"], "fingerprint")
    by_hash: dict[str, Entry] = {}
    for s in data["stores"]:
        for key in ("latin", "map"):
            for v in s.get(key, {}).values():
                by_hash.setdefault(v["h"], Entry(v["cp"], v["conf"], v["method"], v.get("score", 0.0)))
    got = {i: by_hash[h] for i in range(font.count) if (h := bitmap_hash(font, i)) in by_hash}
    return CjkMap(got, "other store", "bitmap hash") if got else None


def store_summary(img) -> dict | None:
    """{glyphs, ...} when the application of `img` has the 12x18 glyph store, else None."""
    app = getattr(getattr(img, "app", None), "content", None)
    font = menutext.find_prop_font(app) if app else None
    return {"glyphs": font.count} if font else None
