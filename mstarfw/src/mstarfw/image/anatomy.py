"""How an image is put together: every part with its place, stored and unpacked size and what it holds in plain words, and
the commands that work on this file (`triage`).

Contents are named from the container format only (menu pictures, menu text, font); everything else is "unknown data".
Partitions in `closed` are listed with id, place, size and checksum result and are not opened. Nothing is written.
"""

from __future__ import annotations

from typing import Any

from mstarfw.codecs import deflate
from mstarfw.codecs.resources import BitmapContainer, Font, StringContainer, detect
from mstarfw.core import containers
from mstarfw.core.checksums import crc16_partition
from mstarfw.core.errors import MstarfwError
from mstarfw.core.io import sha256
from mstarfw.formats import menutext, osdtext
from mstarfw.image import inputchip
from mstarfw.image import layout as layout_mod
from mstarfw.image.access import CLOSED_WHY

END_MARKER = 0xD000


def _holds(content: bytes) -> tuple[str, str | None, int]:
    """(plain words, container kind or None, how many pictures / strings / glyphs)."""
    kind = detect(content)
    try:
        if kind == "mst-bitmaps":
            n = len(BitmapContainer.parse(content).bitmaps)
            return f"menu pictures ({n})", kind, n
        if kind == "mst-strings":
            c = StringContainer.parse(content)
            n = len(c.languages[0]) if c.languages else 0
            return f"menu text ({n} strings in {len(c.languages)} languages)", kind, n
        if kind == "tnof-font":
            f = Font.parse(content)
            return (f"font ({len(f.glyphs)} glyphs, {f.width}x{f.height} px)" if f.glyphs else "font (empty)"), kind, len(f.glyphs)
    except MstarfwError:
        return f"{kind} in a layout this tool cannot read", None, 0
    return "unknown data", None, 0


def _crc(raw: bytes, compressed: bool) -> str:
    """A CRC-16 over a range is not looking at its content. Raw partitions do not all end in one."""
    good = len(raw) > 2 and crc16_partition(raw[:-2]) == int.from_bytes(raw[-2:], "big")
    return "good" if good else "bad" if compressed else "-"


def _partition(data: bytes, ident: int, address: int, stored: int, compressed: bool, closed: frozenset[int], skip: int = 0,
               chip: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {"part": f"{ident:04x}", "address": address, "stored": stored, "unpacked": None, "crc16": "-", "kind": None, "items": 0}
    raw = data[address : address + stored]
    if address + stored > len(data):
        return {**row, "holds": "runs past the end of the file"}
    if ident == END_MARKER:
        return {**row, "holds": "end marker"}
    row["crc16"] = _crc(raw[skip:], compressed)
    if ident in closed:
        return {**row, "holds": f"{chip}: {CLOSED_WHY}" if ident == inputchip.IDENT else CLOSED_WHY}
    if ident == inputchip.IDENT and chip == inputchip.LABEL:
        return {**row, "holds": chip}
    try:
        content = deflate.inflate(raw[skip:])[0] if compressed else raw
    except (MstarfwError, ValueError):
        return {**row, "holds": "does not unpack (damaged, or a format this tool does not know)"}
    if compressed:
        row["unpacked"] = len(content)
    row["holds"], row["kind"], row["items"] = _holds(content)
    return row


def app_text(app: bytes | None, base: int = menutext.BASE) -> dict[str, Any]:
    """Menu text kept inside the application: coded text tables and KTC-style language tables, as `app-strings` finds them.
    `base`: the run-time address of the application's first byte."""
    if not app:
        return {"coded_strings": 0, "language_tables": 0, "languages": [], "letters_known": False}
    coded = sum(len(t["strings"]) for t in osdtext.find_coded_tables(app, 60, 8))
    d = menutext.decode_tables(app, base)
    return {"coded_strings": coded, "language_tables": len(d["tables"]), "languages": [x for x in menutext.language_set(d) if x != "und"],
            "letters_known": d["decoded"]}


def text_command(text: dict[str, Any]) -> str | None:
    """The command that shows most of the menu text in the application as readable words. `text`: from `app_text`."""
    if text["language_tables"] and (text["letters_known"] or not text["coded_strings"]):
        return "app-strings menu"
    return "app-strings list" if text["coded_strings"] else None


def _app_holds(text: dict[str, Any]) -> str:
    words = []
    if text["language_tables"]:
        words.append(f"{text['language_tables']} menu language tables" + (f" ({', '.join(text['languages'][:8])})" if text["languages"] else ""))
    if text["coded_strings"]:
        words.append(f"{text['coded_strings']} coded menu strings")
    return "main program" + (", with " + " and ".join(words) if words else "")


def parts(data: bytes, lay: layout_mod.Layout, closed: frozenset[int], app: bytes | None, text: dict[str, Any]) -> list[dict[str, Any]]:
    """Every part of the image in address order. `app` is the inflated application (None when it does not inflate)."""
    def row(part: str, address: int, stored: int, holds: str, unpacked: int | None = None) -> dict[str, Any]:
        return {"part": part, "address": address, "stored": stored, "unpacked": unpacked, "crc16": "-", "kind": None, "items": 0, "holds": holds}

    head = lay.prefix + containers.PREFIX_LENGTH
    out = [row("boot", 0, lay.prefix, "boot code, loader and the 8051 standby program"),
           row("table", lay.prefix, containers.PREFIX_LENGTH, "partition table and descriptor"),
           row("application", head, max(lay.desc[3] - head, 0), _app_holds(text) if app is not None else "main program (does not unpack)",
               None if app is None else len(app))]
    chip = inputchip.label(sha256(data))
    for e in lay.entries:
        out.append(_partition(data, e.ident, e.address, e.length, bool(e.flags & containers.FLAG_COMPRESSED), closed, chip=chip))
    for q in lay.quirks:
        if q["kind"] == "header-length":
            out.append(_partition(data, int(q["id"], 16), q["stream_at"] - 16, q["stream_length"] + 16, True, closed, skip=16))
    end = max((r["address"] + r["stored"] for r in out), default=0)
    if lay.trailer_at is not None and end <= lay.trailer_at <= len(data) - 4:
        out.append(row("checksum", lay.trailer_at, 4, "CRC-32 of everything before it"))
        end = lay.trailer_at + 4
    if end < len(data):
        out.append(row("after", end, len(data) - end, "outside the partitions (signature text or other flash contents), not opened"))
    return sorted(out, key=lambda r: r["address"])
