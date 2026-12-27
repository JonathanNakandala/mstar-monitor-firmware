"""Search firmware images for a string, a byte sequence or an address (the library behind `mstarfw where`).

Searches the decoded application, every open partition and the start-up area (boot code, standby program) where its key
areas are recorded. Partition 010F (input chip firmware) is searched on the listed images only, without its closed blocks;
0817 and 0827 where they are the released menu data of a listed image (`FirmwareImage.view`). Secure R2 (0109), every other
closed partition and the closed areas of `image.leftout` are never searched or printed. A hit that would touch a blanked area is dropped. A string is looked up as ASCII, UTF-16 (LE and BE) and, in the
application, as KTC/Cooler Master/Dough glyph-index menu text (`mstarfw.formats.menutext`) and as the coded texts of `app-strings list`
(`mstarfw.formats.osdtext`); a hex query is raw bytes.
Offsets are inside the decoded payload ("inflated") or, for raw partitions, also file addresses. Application offsets map to
the run-time address (offset + `containers.app_base` of the file: 0x203800 in nearly every image) and to the function-index label
(run-time minus 0x3800).
Read only; nothing here prints.
"""

from __future__ import annotations

import csv
import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from mstarfw.core import containers
from mstarfw.core.errors import MstarfwError
from mstarfw.formats import menutext, osdtext
from mstarfw.image import inputchip, leftout
from mstarfw.image.model import FirmwareImage

LABEL_SHIFT = containers.PREFIX_LENGTH  # a function index label is the run-time address minus this
ENCODINGS = ("ascii", "utf16le", "utf16be", "menu", "coded")
CONTEXT = 24
NEVER_SEARCHED = frozenset({0x109})  # Secure R2 firmware: never read, searched or printed
MENU_NUMBERS = frozenset({0x817, 0x827})  # searched only as the read-only parts of a view
BOOT = "boot"  # the start-up area: file offsets


@dataclass(frozen=True)
class Region:
    name: str  # "app", "boot" or "part 0820"
    kind: str  # "inflated" or "raw"
    data: bytes = b""
    file_address: int | None = None  # file address of offset 0 (raw partitions only)
    stored_address: int | None = None  # where the (possibly compressed) partition starts in the file
    closed: tuple[tuple[int, int], ...] = ()  # blanked spans of `data`
    areas: tuple[leftout.Area, ...] = ()  # the application's left-out areas
    base: int = menutext.BASE  # the application only: run-time address of offset 0

    def is_open(self, start: int, length: int) -> bool:
        return not any(start < hi and lo < start + length for lo, hi in self.closed)


@dataclass(frozen=True)
class Hit:
    region: str
    kind: str
    offset: int
    encoding: str  # ascii | utf16le | utf16be | menu | coded | hex | glyph | address
    file_address: int | None = None
    runtime: int | None = None
    label: int | None = None
    context: str = ""
    detail: str = ""  # menu: language and string index

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass(frozen=True)
class Function:
    address: int  # index label address
    size: int
    name: str


def regions(img: FirmwareImage) -> list[Region]:
    place = img.places()
    data = img.to_bytes()
    areas = tuple(leftout.of_image(img))
    out = [Region("app", "inflated", leftout.blank(img.app.content, areas), closed=tuple((a.start, a.end) for a in areas), areas=areas,
                  base=containers.app_base(img.desc))]
    held = leftout.boot(data, img.prefix, img.source_sha256)
    if not any(a.start == 0 and a.end >= img.app_start for a in held):
        blank = bytearray(data[: img.app_start])
        for a in held:
            blank[a.start : a.end] = bytes(a.size)
        out.append(Region(BOOT, "raw", bytes(blank), 0, 0, tuple((a.start, a.end) for a in held)))
    for p in (*img.parts, *img.loose):
        if p.opaque or p.content is None or p.ident in NEVER_SEARCHED or p.ident in MENU_NUMBERS and not p.read_only:
            continue
        content, at, closed = p.content, place[p.ident][0], ()
        if p.ident == inputchip.IDENT:  # input chip firmware: searched on listed images only, less its closed blocks
            if not inputchip.is_released(img.source_sha256):
                continue
            content = inputchip.blank(content, img.source_sha256)
            closed = tuple((lo - at, hi - at) for lo, hi, _ in inputchip.closed_spans(img.source_sha256))
        out.append(Region(f"part {p.label()}", "inflated" if p.compressed else "raw", content, None if p.compressed else at, at, closed))
    return out


def load_index(path: str | Path) -> list[Function]:
    """Functions of an index TSV (`address`, `size`, `name` columns), sorted."""
    out: list[Function] = []
    try:
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                try:
                    out.append(Function(int(r["address"], 16), int(r["size"]), r["name"]))
                except (KeyError, ValueError):
                    continue
    except OSError as e:
        raise MstarfwError(f"cannot read index {path}: {e}") from e
    if not out:
        raise MstarfwError(f"{path}: no function rows (need address, size, name columns)")
    out.sort(key=lambda fn: fn.address)
    return out


def enclosing(index: list[Function], label: int) -> Function | None:
    i = bisect_right([fn.address for fn in index], label) - 1
    if i >= 0 and index[i].address <= label < index[i].address + max(index[i].size, 1):
        return index[i]
    return None


# ---- query parsing ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Query:
    kind: str  # string | hex | address | glyph
    text: str
    value: object = None  # hex: bytes, address: int, glyph: list[int]


def parse_query(text: str, mode: str = "auto") -> Query:
    """`auto`: `0x...` of at most 8 digits is an address, `hex:` + bytes is hex, `glyph:` + indices is a glyph string, else a string."""
    if mode not in ("auto", "string", "hex", "address", "glyph"):
        raise MstarfwError(f"unknown query mode {mode!r}")
    t = text
    if mode == "auto":
        if re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", t):
            mode = "address"
        elif t.lower().startswith("hex:"):
            mode, t = "hex", t[4:]
        elif t.lower().startswith("glyph:"):
            mode, t = "glyph", t[6:]
        else:
            mode = "string"
    if mode == "address":
        try:
            return Query("address", text, int(t, 16))
        except ValueError as e:
            raise MstarfwError(f"not an address: {text!r}") from e
    if mode == "hex":
        try:
            b = bytes.fromhex(re.sub(r"[\s,:]|0x", "", t))
        except ValueError as e:
            raise MstarfwError(f"not hex bytes: {text!r}") from e
        if not b:
            raise MstarfwError("empty hex query")
        return Query("hex", text, b)
    if mode == "glyph":
        try:
            g = [int(x, 0) for x in re.split(r"[\s,]+", t.strip()) if x]
        except ValueError as e:
            raise MstarfwError(f"not glyph indices: {text!r}") from e
        if not g:
            raise MstarfwError("empty glyph query")
        return Query("glyph", text, g)
    if not t:
        raise MstarfwError("empty query")
    return Query("string", text)


# ---- searching ----------------------------------------------------------------------------------------------


def _find_all(data: bytes, needle: bytes, ignore_case: bool) -> list[int]:
    if ignore_case:
        return [m.start() for m in re.finditer(re.escape(needle), data, re.I | re.S)]
    out, i = [], data.find(needle)
    while i >= 0:
        out.append(i)
        i = data.find(needle, i + 1)
    return out


def _ascii_context(data: bytes, at: int, n: int) -> str:
    lo, hi = at, at + n
    while lo > 0 and at - lo < CONTEXT and 32 <= data[lo - 1] < 127:
        lo -= 1
    while hi < len(data) and hi - (at + n) < CONTEXT and 32 <= data[hi] < 127:
        hi += 1
    return data[lo:hi].decode("latin-1")


def _make_hit(r: Region, off: int, enc: str, *, context: str = "", detail: str = "") -> Hit:
    app = r.name == "app"
    return Hit(r.name, r.kind, off, enc, None if r.file_address is None else r.file_address + off,
               off + r.base if app else None, off + r.base - LABEL_SHIFT if app else None, context, detail)


def scan_blob(blob: bytes) -> list[list[tuple[int, int]]]:
    """Strings of one menu blob as lists of (glyph index, byte position in the blob); mirrors `menutext.parse_blob`."""
    out: list[list[tuple[int, int]]] = []
    cur: list[tuple[int, int]] = []
    page, i = 0, 0
    while i < len(blob):
        b = blob[i]
        if b == menutext.ESCAPE and i + 1 < len(blob):
            page, i = blob[i + 1], i + 2
            continue
        if b == 0:
            out.append(cur)
            cur = []
        else:
            cur.append((menutext.PAGE_STRIDE * page + b, i))
        i += 1
    if cur:
        out.append(cur)
    return out


def menu_hits(r: Region, query: Query, ignore_case: bool = False, tables: dict | None = None) -> list[Hit]:
    """Matches of a string (or a glyph-index list) inside the application's menu language tables."""
    if r.name != "app":
        return []
    dec = tables if tables is not None else menutext.decode_tables(r.data, r.base)
    out: list[Hit] = []
    for t in dec["tables"]:
        for lang in t["languages"]:
            for si, glyphs in enumerate(scan_blob(r.data[lang["offset"] : lang["offset"] + lang["length"]])):
                for pos in _match_menu_string(glyphs, query, ignore_case):
                    text = menutext.to_text([g for g, _ in glyphs], fold=True)
                    out.append(_make_hit(r, lang["offset"] + glyphs[pos][1], "menu", context=text,
                                         detail=f"{lang['language']} string {si}"))
    return out


def coded_hits(r: Region, query: Query, ignore_case: bool = False) -> list[Hit]:
    """Matches in the coded texts of the application, the ones `app-strings list` shows. One byte is one character there."""
    if r.name != "app":
        return []
    pattern = re.compile(re.escape(query.text), re.I if ignore_case else 0)
    return [_make_hit(r, s.offset + m.start(), "coded", context=s.text)
            for t in osdtext.find_coded_tables(r.data) for s in t["strings"] for m in pattern.finditer(s.text)
            if r.is_open(s.offset + m.start(), len(query.text))]


def _match_menu_string(glyphs: list[tuple[int, int]], query: Query, ignore_case: bool) -> list[int]:
    idx = [g for g, _ in glyphs]
    if query.kind == "glyph":
        want = list(query.value)  # type: ignore[arg-type]
        return [i for i in range(len(idx) - len(want) + 1) if idx[i : i + len(want)] == want]
    found: set[int] = set()
    for fold in (True, False):
        text = "".join(menutext.to_text([g], fold=fold) if g in menutext.PAGE0 else "\0" for g in idx)
        q = query.text
        flags = re.I if ignore_case else 0
        found.update(m.start() for m in re.finditer(re.escape(q), text, flags))
    return sorted(found)  # to_text gives one character per glyph, so text positions are glyph positions


def search_regions(rs: list[Region], query: Query, encodings: tuple[str, ...] = ENCODINGS, ignore_case: bool = False,
                   max_hits: int = 200) -> list[Hit]:
    hits: list[Hit] = []
    seen: set[tuple] = set()

    def add(h: Hit) -> None:
        k = (h.region, h.offset, h.encoding)
        if k not in seen and len(hits) < max_hits:
            seen.add(k)
            hits.append(h)

    if query.kind == "address":
        raise MstarfwError("use locate() for address queries")
    for r in rs:
        if query.kind == "hex":
            for off in _find_all(r.data, query.value, False):  # type: ignore[arg-type]
                if r.is_open(off, len(query.value)):  # type: ignore[arg-type]
                    add(_make_hit(r, off, "hex"))
            continue
        if query.kind == "string":
            for enc, codec in (("ascii", "latin-1"), ("utf16le", "utf-16-le"), ("utf16be", "utf-16-be")):
                if enc not in encodings:
                    continue
                try:
                    needle = query.text.encode(codec)
                except UnicodeEncodeError:
                    continue
                for off in _find_all(r.data, needle, ignore_case and enc == "ascii"):
                    if not r.is_open(off, len(needle)):
                        continue
                    ctx = _ascii_context(r.data, off, len(needle)) if enc == "ascii" else query.text
                    add(_make_hit(r, off, enc, context=ctx))
        if query.kind in ("string", "glyph") and "menu" in encodings:
            for h in menu_hits(r, query, ignore_case):
                add(h)
        if query.kind == "string" and "coded" in encodings:
            for h in coded_hits(r, query, ignore_case):
                add(h)
    # a little-endian UTF-16 string preceded by a NUL also matches as big-endian one byte earlier: keep the LE reading
    le = {(h.region, h.offset) for h in hits if h.encoding == "utf16le"}
    hits = [h for h in hits if not (h.encoding == "utf16be" and (h.region, h.offset + 1) in le)]
    return sorted(hits, key=lambda h: (h.region != "app", h.region, h.offset, h.encoding))


def locate(img: FirmwareImage, address: int, mode: str = "runtime") -> dict:
    """Where an address falls in one image. `mode`: runtime, label (index), app (application offset) or file (file address).
    Result keys: region, kind, offset, file_address, runtime, label, stored_address; region is None if it is outside everything searchable.
    `left_out` (an `Area`) is there when the address lies in an area that is left out on purpose."""
    rs = regions(img)
    app = rs[0]
    if mode in ("runtime", "label", "app"):
        off = address - {"runtime": app.base, "label": app.base - LABEL_SHIFT, "app": 0}[mode]
        if 0 <= off < len(app.data):
            h = _make_hit(app, off, "address")
            area = leftout.at(app.areas, leftout.APPLICATION, off)
            return {"region": "app", "kind": "inflated", "offset": off, "file_address": None, "runtime": h.runtime,
                    "label": h.label, "stored_address": img.app_start} | ({"left_out": area} if area else {})
        return {"region": None, "reason": f"{address:#x} is outside the application ({len(app.data):#x} bytes inflated)"}
    if mode != "file":
        raise MstarfwError(f"unknown address mode {mode!r}")
    place = img.places()
    area = leftout.at(leftout.of_file(img), leftout.FILE, address)
    if area is not None:
        return {"region": None, "file_address": address, "left_out": area, "reason": f"file address {address:#x} is {area.sentence()}"}
    for r in rs[1:]:
        if r.name == BOOT:
            if address < len(r.data):
                return {"region": BOOT, "kind": "raw", "offset": address, "file_address": address, "runtime": None, "label": None, "stored_address": 0}
            continue
        ident = int(r.name.split()[1], 16)
        at, length = place[ident]
        if at <= address < at + length:
            if r.file_address is not None:
                return {"region": r.name, "kind": "raw", "offset": address - at, "file_address": address, "runtime": None,
                        "label": None, "stored_address": at}
            return {"region": r.name, "kind": "inflated", "offset": None, "file_address": address, "runtime": None, "label": None,
                    "stored_address": at, "reason": "inside the compressed stream; no decoded offset"}
    if img.app_start <= address < img.app_start + len(img.app.stream) + 6:
        return {"region": "app", "kind": "inflated", "offset": None, "file_address": address, "runtime": None, "label": None,
                "stored_address": img.app_start, "reason": "inside the compressed application stream; no decoded offset"}
    return {"region": None, "reason": f"file address {address:#x} belongs to no partition, or is outside the image: not searched"}


def bytes_at(img: FirmwareImage, loc: dict, n: int = 16) -> bytes | None:
    """The `n` decoded bytes at a located address (application and non-opaque partitions only); None if a left-out area is among them."""
    if loc.get("region") is None or loc.get("offset") is None:
        return None
    for r in regions(img):
        if r.name == loc["region"]:
            if not r.is_open(loc["offset"], n):
                return None
            return r.data[loc["offset"] : loc["offset"] + n]
    return None
