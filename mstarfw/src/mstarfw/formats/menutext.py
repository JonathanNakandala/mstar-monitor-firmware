"""The user-menu text of the KTC / Cooler Master / Dough applications: per-language code blobs and the glyph store.

Facts (KTC M27P20 Pro, Cooler Master GP27U; code reading of the disassembly plus decoding):

* [C] The menu text is not Unicode, not a string container in flash and not the 0820-style bin the Dell uses. It is a
  set of **language tables** in the application: each table is an array of 8-byte records `{u32 pointer, u32 length}`,
  one per language, whose blobs follow one another in memory (so record i+1 points at pointer_i + length_i). Every
  blob holds the NUL-separated strings of one menu page in one language. The record array is read by the menu code as
  `table[language_index]` (the main-menu page: a loader function passes the blob to the OSD text renderer).
* [C] Inside a blob a byte is a **glyph index** into one shared glyph store; `0x00` ends a string; `0xFF NN` selects page
  NN, after which a byte `c` means glyph `256 * NN + c` (glyph 0 of every page is blank or a placeholder: code 0 is the terminator) (the page persists across NULs until the next `0xFF NN`).
  Page 0 is Latin: 1 is the space, 2..11 are the digits, 0x0C..0x25 `A`..`Z`, 0x26..0x3F `a`..`z`, 0x40.. punctuation,
  accented Latin, Turkish and Cyrillic letters (see `PAGE0`), 0xA0.. simplified Chinese words. The pages above 0 hold
  simplified Chinese, Korean, Japanese and traditional Chinese glyphs in the order the languages were added.
* [C] The glyph store is two arrays: `T1`, `u16` word offsets (one per glyph, strictly increasing, first 0), and
  `W`, a `u16` word stream. Glyph `i` is at `W[T1[i]]`: one metrics word (`left_pad << 4 | right_pad`, so the advance
  is `12 - left_pad - right_pad`) followed by run-length rows, each word a 4-bit repeat count and a 12-bit row bitmap
  (bit 11 leftmost), 18 rows in all. Rows are the same coding as the factory-menu glyph table (`osdtext`), and
  `T1[i + 1] - T1[i]` equals the words the glyph occupies, which is how `find_prop_font` proves it found the right
  arrays. In the KTC image `T1` ends where the first language blob starts.
* [I] Unicode values of the Latin, Turkish and Cyrillic glyphs in `PAGE0` come from reading the rendered glyphs. The CJK
  glyphs got their code points by discovery (`cjkmap` / `cjkdiscover`, data/cjkmap.json): about two thirds of the used glyphs
  in the KTC and GP27U images, each with a confidence; the rest print as `{glyph:0xNNN}` and can be drawn with `render_string`.
  A table entry's `strings` keeps the tokens, its `unicode` list uses the discovered characters where there are any.
* [I] Several Cyrillic look-alike glyphs (0x6A `a`, 0x63 `o`, 0x64 `p`, 0x65 `c`, 0x66 `e`, 0x62 `x`) are used for Latin
  words too (Spanish `Fotografia` ends in glyph 0x6A); `PAGE0` keeps them Cyrillic and `to_latin` folds them.
"""

from __future__ import annotations

import struct
from array import array
from dataclasses import dataclass, field

from mstarfw.core import bulkcore
from mstarfw.core.containers import DEFAULT_APP_BASE

BASE = DEFAULT_APP_BASE  # application offset + this = run-time address of the pointers in the records; a caller with a file gives the file's own
ESCAPE = 0xFF
PAGE_STRIDE = 256
ROWS = 18
WIDTH = 12

# Page 0 glyph index -> character (rendered and read, KTC glyph store). 0 is a placeholder glyph, 1 the space.
PAGE0: dict[int, str] = {1: " "}
PAGE0.update({2 + i: str(i) for i in range(10)})
PAGE0.update({0x0C + i: chr(65 + i) for i in range(26)})
PAGE0.update({0x26 + i: chr(97 + i) for i in range(26)})
_ROWS_40_9F = (  # 16 glyphs per row, starting at 0x40 (read from the rendered glyphs)
    "/@:()'.-ñçêë!ийé",
    "ãáüèõóюíÜÂÉÍÃÓÇФ",
    "Й,хорсейилаьßДдâ",
    "вШщэкнмИşŞäъЯятю",
    "чЧыГгЭЗзПплцЦжуФ",
    "ШфЛБİбöığĂôàùЩõÛ",
)
for _row, _chars in enumerate(_ROWS_40_9F):
    PAGE0.update({0x40 + 16 * _row + k: c for k, c in enumerate(_chars)})
PAGE0[0x9A] = "ô"
PAGE0[0x9B] = "à"
PAGE0[0x9C] = "ù"
PAGE0[0x9D] = "Щ"
PAGE0[0x9E] = "õ"
PAGE0[0x9F] = "Û"

_FOLD = {0x6A: "a", 0x63: "o", 0x64: "p", 0x65: "c", 0x66: "e", 0x62: "x"}


def glyph_char(index: int) -> str | None:
    """The character of a page-0 glyph, or None (CJK and unread glyphs)."""
    return PAGE0.get(index)


# ---- the glyph store ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PropFont:
    """The two arrays of the proportional menu font: `t1` offsets into the word stream at application offset `w`."""

    t1_at: int
    w_at: int
    t1: tuple[int, ...]
    app: bytes = field(repr=False, compare=False, default=b"")

    @property
    def count(self) -> int:
        return len(self.t1)

    def glyph(self, index: int) -> tuple[int, list[int]]:
        """(metrics word, 18 row bitmaps) of glyph `index`."""
        if not 0 <= index < self.count:
            raise IndexError(index)
        return _decode_glyph(self.app, self.w_at + 2 * self.t1[index])[:2]

    def advance(self, index: int) -> int:
        h = self.glyph(index)[0]
        return WIDTH - (h >> 4) - (h & 0xF)


def _decode_glyph(app: bytes, p: int) -> tuple[int, list[int], int]:
    """(metrics, rows, end offset) of the glyph record at `p`; ValueError if it does not decode to 18 rows."""
    if p + 2 > len(app):
        raise ValueError("past the end")
    (hdr,) = struct.unpack_from("<H", app, p)
    p += 2
    rows: list[int] = []
    while len(rows) < ROWS:
        if p + 2 > len(app):
            raise ValueError("past the end")
        (v,) = struct.unpack_from("<H", app, p)
        p += 2
        if v >> 12 == 0:
            raise ValueError("zero run")
        rows += [v & 0xFFF] * (v >> 12)
    if len(rows) != ROWS:
        raise ValueError("not 18 rows")
    return hdr, rows, p


def _t1_candidates(app: bytes, min_glyphs: int):
    """(offset, entries) of every even-aligned u16 run that starts at 0 and strictly increases in small steps."""
    n = len(app) // 2
    words = array("H")
    words.frombytes(app[: 2 * n])
    if struct.pack("=H", 1) != struct.pack("<H", 1):  # pragma: no cover  (big-endian host)
        words.byteswap()
    i = 0
    while i < n - min_glyphs:
        if words[i] != 0 or words[i + 1] == 0 or not 2 <= words[i + 1] <= 40:
            i += 1
            continue
        j = i + 1
        while j < n and 2 <= words[j] - words[j - 1] <= 40:
            j += 1
        if j - i >= min_glyphs:
            yield 2 * i, list(words[i:j])
            i = j
        else:
            i += 1


def find_prop_font(app: bytes, min_glyphs: int = 200) -> PropFont | None:
    """Locate T1 and W: a T1 candidate is accepted when a word stream exists at which glyph after glyph decodes to
    exactly the T1 step. Returns None when the application has no such store."""
    core = bulkcore.native()
    if core is not None and min_glyphs >= 1 and isinstance(app, (bytes, bytearray)):
        found = core.bulk_find_prop_font(bytes(app), min_glyphs)
        if found is None:
            return None
        at, w, count = found
        return PropFont(at, w, struct.unpack_from(f"<{count}H", app, at), app)
    for at, t1 in _t1_candidates(app, min_glyphs):
        step0 = t1[1] - t1[0]
        # a glyph record starts with a metrics word and then (count, row) words; try every even offset as W
        for w in range(0, len(app) - 2 * t1[-1], 2):
            try:
                if (_decode_glyph(app, w)[2] - w) // 2 != step0:
                    continue
                ok = True
                for i in range(1, min(len(t1) - 1, 12)):
                    if (_decode_glyph(app, w + 2 * t1[i])[2] - w) // 2 != t1[i + 1]:
                        ok = False
                        break
                if not ok:
                    continue
                # trim the array to the entries that keep decoding (the array can run into the next table)
                n = 0
                for i in range(len(t1) - 1):
                    if (_decode_glyph(app, w + 2 * t1[i])[2] - w) // 2 != t1[i + 1]:
                        break
                    n = i + 1
                # the last T1 entry is a glyph too (the word stream ends where T1 starts in the KTC and GP27U images)
                if n >= min_glyphs:
                    return PropFont(at, w, tuple(t1[: n + 1]), app)
            except ValueError:
                continue
    return None


def render_string(font: PropFont, indices: list[int], on: str = "#", off: str = ".", gap: int = 1) -> list[str]:
    """ASCII art of a glyph-index string: 18 lines (glyphs are drawn 12 wide minus their padding)."""
    lines = ["" for _ in range(ROWS)]
    for i in indices:
        hdr, rows = font.glyph(i)
        left, right = hdr >> 4, hdr & 0xF
        for y, r in enumerate(rows):
            lines[y] += "".join(on if r >> (WIDTH - 1 - x) & 1 else off for x in range(left, WIDTH - right)) + off * gap
    return lines


# ---- language tables ----------------------------------------------------------------------------------------


def parse_blob(blob: bytes) -> list[list[int]]:
    """Glyph-index strings of one blob (`0xFF NN` selects page NN, `0x00` ends a string; the page persists)."""
    out: list[list[int]] = []
    cur: list[int] = []
    page = 0
    i = 0
    while i < len(blob):
        b = blob[i]
        if b == ESCAPE and i + 1 < len(blob):
            page = blob[i + 1]
            i += 2
            continue
        i += 1
        if b == 0:
            out.append(cur)
            cur = []
        else:
            cur.append(PAGE_STRIDE * page + b)
    if cur:
        out.append(cur)
    return out


def to_text(indices: list[int], fold: bool = False, unknown: str = "{glyph:%#x}") -> str:
    """Text of a glyph-index string; glyphs without a known character are shown as `{glyph:0xNNN}`."""
    out = []
    for g in indices:
        c = PAGE0.get(g)
        if c is not None and fold and g in _FOLD:
            c = _FOLD[g]
        out.append(c if c is not None else unknown % g)
    return "".join(out)


def _unknown_share(indices_by_string: list[list[int]]) -> float:
    """Share of glyphs that are neither a known page-0 character nor a space: CJK glyphs and composed diacritics."""
    glyphs = [g for s in indices_by_string for g in s]
    return sum(g not in PAGE0 for g in glyphs) / len(glyphs) if glyphs else 0.0


def script_of_blob(indices_by_string: list[list[int]]) -> str:
    """'latin' (also when a few unread diacritic glyphs occur, as in Vietnamese), 'cyrillic' when Cyrillic letters occur
    outside the look-alike set and no CJK, else 'cjk'. A blob whose glyphs are mostly not known characters is 'cjk'."""
    glyphs = {g for s in indices_by_string for g in s}
    if any(0xA0 <= g < 0x100 for g in glyphs) or _unknown_share(indices_by_string) > 0.35:
        return "cjk"  # refined by label_cjk (Vietnamese diacritic text is Latin with many unread glyphs)
    cyr = [g for g in glyphs if (c := PAGE0.get(g)) and "\u0400" <= c <= "\u04ff" and g not in _FOLD]
    return "cyrillic" if cyr else "latin"


# Latin-script language hints from letters (and a few words) that only that language's strings contain.
_LATIN_HINTS = (
    ("tr", set("şŞİığĞ")),
    ("pt", set("ãõÃÕ")),
    ("de", set("ßÜ")),
    ("es", set("ñ")),
    ("fr", set("êëâÂÉ")),
)
_LATIN_WORDS = (
    ("de", ("Eingabe", "Anzeigen", "Farbe", "Helligkeit", "Kontrast", "Ein", "Aus", "Erweitert", "Farbton", "Rot", "Blau")),
    ("es", ("Entrada", "Pantalla", "Brillo", "Apagado", "Encendido", "Usuario", "Contraste", "Ajuste", "Imagen")),
    ("fr", ("Source", "Affichage", "Couleur", "Luminosit", "Automatique", "Utilisateur", "Entr", "Image", "Rouge", "Vert")),
    ("it", ("Colore", "Contrasto", "Utente", "Normale", "Rosso", "Verde", "Segnale", "Impostazione", "Selezione")),
    ("nl", ("Invoer", "Gebruiker", "Helderheid", "Aan", "Uit", "Laag", "Midden", "Hoog", "Weergave")),
    ("pt", ("Brilho", "Utilizador", "Desligado", "Entrada")),
    ("fi", ("Tulo", "asetus", "Peliasetukset", "Automaattinen", "signaalia", "Tehokas", "Systeemi", "Kuvan", "Värin")),
)


def guess_latin_language(texts: list[str]) -> str:
    """Best-effort language code of a Latin-script blob from its strings: 'en' when no other hint matches [I]."""
    joined = " ".join(texts)
    chars = set(joined)
    scores: dict[str, int] = {}
    for lang, letters in _LATIN_HINTS:
        n = len(chars & letters)
        if n:
            scores[lang] = scores.get(lang, 0) + 2 * n
    low = {w.lower() for w in joined.replace("_", " ").split()}
    for lang, ws in _LATIN_WORDS:
        for w in ws:
            wl = w.lower()
            if wl in low or (len(w) >= 4 and any(x.startswith(wl) or wl in x for x in low if len(x) >= len(wl))):
                scores[lang] = scores.get(lang, 0) + 1
    if joined.count("{glyph") >= 4 and max(scores.values(), default=0) < 2:
        return "latin-ext"  # unread composed diacritics, as in Vietnamese
    if not scores:
        return "en"
    return max(scores, key=lambda k: (scores[k], k == "de"))


CJK_LABELS = ("zh-Hans", "zh-Hant", "ko", "ja")  # columns 1..4 of the main-menu table in the KTC and GP27U images [I: read by eye]


@dataclass(frozen=True)
class LanguageTable:
    """One menu page: `record_at` (application offset of the record array) and one blob per language."""

    record_at: int
    blobs: tuple[tuple[int, int], ...]  # (application offset, length) per language

    def strings(self, app: bytes, language: int) -> list[list[int]]:
        o, n = self.blobs[language]
        return parse_blob(app[o : o + n])


def find_language_tables(app: bytes, base: int = BASE, min_languages: int = 6, max_blob: int = 0x800) -> list[LanguageTable]:
    """Chains of `{pointer, length}` records whose blobs are contiguous, in the application (`base`: run-time address of
    application offset 0). A chain of at least `min_languages` records whose blobs lie inside the application and parse
    as glyph strings is a table."""
    n = len(app)
    out: list[LanguageTable] = []
    i = 0
    while i + 8 <= n:
        p, ln = struct.unpack_from("<II", app, i)
        if i % 4 == 0 and base <= p < base + n and 0 < ln <= max_blob:
            j, cur, blobs = i, p, []
            while j + 8 <= n:
                q, m = struct.unpack_from("<II", app, j)
                if q != cur or not 0 < m <= max_blob or q - base + m > n:
                    break
                blobs.append((q - base, m))
                cur = q + m
                j += 8
            if len(blobs) >= min_languages and not any(o < j and o + ln > i for o, ln in blobs) and _looks_like_text(app, blobs):
                out.append(LanguageTable(i, tuple(blobs)))
                i = j
                continue
        i += 4
    return out


def _looks_like_text(app: bytes, blobs: list[tuple[int, int]]) -> bool:
    """Every blob ends with NUL and its escape bytes are well formed."""
    for o, ln in blobs:
        b = app[o : o + ln]
        if not b or b[-1] != 0:
            return False
        k = 0
        while k < len(b):
            if b[k] == ESCAPE:
                if k + 1 >= len(b) or b[k + 1] > 8:
                    return False
                k += 2
            else:
                k += 1
    return True


def label_cjk(entries: list[dict]) -> None:
    """Label the CJK entries by record position [I]: positions 1..4 of the tables are, in the KTC and GP27U images,
    simplified Chinese, traditional Chinese, Korean and Japanese (rendered and read by eye with `render_string`; they
    hold only glyphs of those scripts, with English words where a page did not translate a string). Entries at other
    positions that hold unread glyphs keep 'cjk', or 'latin-ext' when the text is Latin with unread diacritics (the
    Vietnamese column of the GP27U)."""
    for e in entries:
        if 1 <= e["index"] <= len(CJK_LABELS) and any(g not in PAGE0 for s in e["glyphs"] for g in s):
            e["language"] = CJK_LABELS[e["index"] - 1]
            e["script"] = "cjk"
        elif e["script"] == "cjk" and _unknown_share(e["glyphs"]) < 0.35:
            e["script"] = "latin"


def decode_tables(app: bytes, base: int = BASE) -> dict:
    """All language tables of an application decoded: {glyph_count, font, tables: [{record_at, languages: [{index,
    offset, length, script, language, strings, glyphs}]}]}. Strings with unread glyphs keep `{glyph:0xNNN}` tokens."""
    font = find_prop_font(app)
    from mstarfw.formats import cjkmap  # discovered Unicode of the glyphs (data/cjkmap.json); lazy: cjkmap imports this module

    cm = cjkmap.for_font(font)
    res = []
    flat = []
    for t in find_language_tables(app, base):
        langs = []
        for li, (o, ln) in enumerate(t.blobs):
            strs = parse_blob(app[o : o + ln])
            texts = [to_text(s, fold=True) for s in strs]
            script = script_of_blob(strs) if font else "und"
            e = {"index": li, "offset": o, "length": ln, "script": script,
                 "language": guess_latin_language(texts) if script == "latin" else script, "strings": texts, "glyphs": strs,
                 "unicode": [cm.text(g, fold=True) for g in strs] if cm else texts}  # `strings` keeps {glyph:0xNNN} tokens
            langs.append(e)
        res.append({"record_at": t.record_at, "languages": langs})
        flat.extend(langs)
    if font:
        label_cjk(flat)
    # without the glyph store the code alphabet is unknown (Dough: same records, another alphabet [U]; Dell: other chains of
    # pointer/length records), so the entries stay unlabelled ('und')
    return {"glyph_count": font.count if font else None, "font": font, "decoded": font is not None, "tables": res}


def language_set(decoded: dict) -> dict[str, int]:
    """How many table entries carry each language label."""
    out: dict[str, int] = {}
    for t in decoded["tables"]:
        for e in t["languages"]:
            out[e["language"]] = out.get(e["language"], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))
