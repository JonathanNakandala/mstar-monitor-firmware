"""What the reading commands leave out of a firmware file, and the words they say it with.

The reading commands skip the same areas of the application (`application`), of the start-up area (`boot`) and the same
partitions (`partitions`), blank them the same way (`blank`) and report them the same way (`show`, `announce`). Which areas those are comes from the protected-domain data alone; this module
adds no rule. It gives every area one of two grades:

* copy protection: identified by what it does;
* precaution: closed though it may be something else (a partition known only by its number, a register that shares a block, an
  area whose use nobody has worked out).

Places, lengths and recorded reasons only: nothing here reads, hashes or prints what is in an area.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from mstarfw import protected
from mstarfw.core import containers
from mstarfw.core.io import sha256
from mstarfw.image import bootareas, inputchip
from mstarfw.report import Report, Table

if TYPE_CHECKING:
    from mstarfw.image.model import FirmwareImage

COPY, CAUTION = "copy protection", "precaution"
GRADES = {COPY: "identified by what it does", CAUTION: "closed to be safe, it may be something else"}
APPLICATION = "application"
FILE = "file"
END_MARKER = 0xD000
REGISTERS, REGISTERS_END = 0xA0000000, 0xA1000000
STANDBY_MAILBOX = (0x103380, 0x10338E)  # ordinary mailbox registers in the block of the HDCP messages (the reason in the data says so)
SECURE = "firmware of the secure processor"
BY_NUMBER = {
    0x0107: f"known only by its number: on a related projector probably the {SECURE}",
    0x0109: f"known only by its number: on known monitors the {SECURE}",
    0x010A: f"known only by its number: on a related monitor the {SECURE}",
    0x010F: "known only by its number: on known monitors the firmware of an input chip",
    0x0816: "known only by its number: on a known monitor menu pictures",
    0x0817: "known only by its number: menu pictures on known monitors, called a key partition in one document",
    0x0826: "known only by its number: on a known monitor menu texts",
    0x0827: "known only by its number: menu texts on known monitors, called a key partition in one document",
}
DENSE = "dense block in the input chip's firmware, use not known"
NO_PARTITION = "nothing left out: every partition of this file may be read"
MENU = {0x0816: "menu pictures", 0x0817: "menu pictures", 0x0826: "menu texts", 0x0827: "menu texts"}


@dataclass(frozen=True, order=True)
class Area:
    """`[start, end)` in `space`: the unpacked application, or the file."""

    space: str
    start: int
    end: int
    what: str
    grade: str

    @property
    def size(self) -> int:
        return self.end - self.start

    def sentence(self) -> str:
        return f"left out by mstarfw: {self.grade} ({self.what})"

    def as_dict(self, base: int | None = None) -> dict[str, Any]:
        """`base`: the run-time address of the application's first byte, where it is known."""
        run = {"address": self.start + base} if base is not None and self.space == APPLICATION else {}
        return {"in": self.space, "start": self.start, "end": self.end, **run, "bytes": self.size, "what": self.what, "grade": self.grade}


# -- what is left out ---------------------------------------------------------------------------------------------------------


def _describe(r: protected.Range) -> tuple[str, str]:
    """(plain words, grade) of a recorded range of the application."""
    if r.space == "ap-code" and r.tag == "[C]":
        loads = r.id.lower().startswith("secure r2")
        return (f"code that loads the {SECURE}" if loads else "code that passes HDCP messages"), COPY
    return "recorded as protected, use not confirmed", CAUTION


def _ranges(data: bytes, digest: str | None) -> list[protected.Range]:
    """The recorded ranges of a file: listed by its hash, or by its layout."""
    return bootareas.ranges_of(digest or sha256(data), data=data)


def application(data: bytes, app_size: int, digest: str | None = None) -> list[Area]:
    """The closed areas of the application. The one place that decides this for every command. `digest`: the file's SHA-256,
    where it is known already."""
    out: dict[tuple[int, int], Area] = {}
    for r in _ranges(data, digest):
        if r.domain == "hdcp" and r.space in protected.APP_SPACES:
            # the fixed address of the protected-area data, not the one in the file (see protected.APP_BASE)
            shift = protected.APP_BASE if r.space == "ap-code" else 0
            lo, hi = r.span(app_size + shift)
            span = max(lo - shift, 0), min(hi - shift, app_size)
            area = Area(APPLICATION, *span, *_describe(r))
            if span[0] < span[1] and (span not in out or area.grade == COPY):
                out[span] = area
    return sorted(out.values())


def of_image(img: FirmwareImage) -> list[Area]:
    """`application` for a parsed image."""
    return application(img.to_bytes(), len(img.app.content), img.source_sha256)


def partition_words(ident: int, record: protected.Range | None) -> tuple[str, str]:
    """(plain words, grade) of a partition that a command does not open. `record`: what the protected-area data says about it."""
    if record is not None:
        released = record.classification is not None and record.classification.state == "general"
        if released and ident in MENU:
            return f"{MENU[ident]} on this monitor, not opened by this command", CAUTION
        if released and record.role == "peripheral-firmware":
            return "firmware of an input chip, not opened by this command", CAUTION
        if record.role == "secure-r2-firmware":
            return (SECURE, COPY) if record.tag == "[C]" else (f"probably the {SECURE}", CAUTION)
    return BY_NUMBER.get(ident, "known only by its number"), CAUTION


def partitions(img: FirmwareImage) -> dict[int, tuple[str, str]]:
    """Partition id -> (plain words, grade) for every partition that is not opened; the end marker is none of them."""
    records = {r.id: r for r in _ranges(img.to_bytes(), img.source_sha256) if r.kind == "partition" and r.domain == "hdcp"}
    return {p.ident: partition_words(p.ident, records.get(f"{p.ident:04x}")) for p in img.parts if p.ident != END_MARKER
            and (p.opaque or p.ident == inputchip.IDENT and not inputchip.is_released(img.source_sha256))}


def boot(data: bytes, prefix: int, digest: str | None = None) -> list[Area]:
    """The closed areas of `[0, prefix + 0x3800)`: the recorded key areas, and every standby bank without a record."""
    return [Area(FILE, c.start, c.end, c.what, COPY if c.certain else CAUTION) for c in bootareas.closed(prefix, _ranges(data, digest))]


def of_file(img: FirmwareImage) -> list[Area]:
    """Everything `where` does not search because it is, or may be, protected: application, boot area, partitions."""
    out = [*of_image(img), *boot(img.to_bytes(), img.prefix, img.source_sha256)]
    return sorted(out + closed_parts(img))


def closed_parts(img: FirmwareImage) -> list[Area]:
    """The closed partitions of `img`, and the closed blocks of an open partition 010F."""
    place, closed = img.layout_of(), partitions(img)
    out = [Area(FILE, place[i][0], sum(place[i]), f"partition {i:04x}, {what}", grade) for i, (what, grade) in closed.items()]
    if img.has_part(inputchip.IDENT) and inputchip.IDENT not in closed:
        out += _blocks(img.source_sha256 or "")
    return sorted(out)


def of_parsed(img: containers.Image) -> list[Area]:
    """The closed partitions of an image as `core.containers` parses it, after `access.close_parsed` or `access.view_parsed`."""
    digest = sha256(img.data)
    records = {r.id: r for r in _ranges(img.data, digest) if r.kind == "partition" and r.domain == "hdcp"}
    out = []
    for i, p in img.partitions.items():
        if p.opaque_reason and i != END_MARKER:
            what, grade = partition_words(i, records.get(f"{i:04x}"))
            out.append(Area(FILE, p.entry.address, p.entry.address + p.entry.length, f"partition {i:04x}, {what}", grade))
    return sorted(out + (_blocks(digest) if inputchip.IDENT in img.partitions else []))


def _blocks(digest: str) -> list[Area]:
    """The closed blocks of partition 010F where the partition itself is open."""
    return [Area(FILE, lo, hi, DENSE, CAUTION) for lo, hi, _ in inputchip.closed_spans(digest)]


def of_spans(data: bytes, spans: Iterable[tuple[int, int, str]], opened: Iterable[int] = ()) -> list[Area]:
    """The same words for the spans of `image.access` (start, end, name). `opened`: partitions that are read all the same."""
    ranges, out = _ranges(data, None), set()
    records = {r.id: r for r in ranges if r.kind == "partition" and r.domain == "hdcp"}
    known = bootareas.records(ranges)
    vague = {(r.start, r.end) for r in known if r.tag == "[U]"}
    keys = [(c.start, c.end, c.certain) for c in bootareas.merged([r for r in known if r.tag != "[U]"])]
    for lo, hi, why in spans:
        if number := re.fullmatch(r"(?:partition )?([0-9a-f]{4})", why):
            i = int(number[1], 16)
            what, grade = partition_words(i, records.get(f"{i:04x}"))
            if i not in opened:
                out.add(Area(FILE, lo, hi, f"partition {i:04x}, {what}", grade))
        elif found := next((k for k in keys if k[0] <= lo and hi <= k[1]), None):
            out.add(Area(FILE, found[0], found[1], bootareas.KEY_AREA if found[2] else f"probably the {bootareas.KEY_AREA}", COPY if found[2] else CAUTION))
        elif why == inputchip.CLOSED_BLOCK:
            out.add(Area(FILE, lo, hi, DENSE, CAUTION))
        else:
            out.add(Area(FILE, lo, hi, bootareas.SOMEWHERE if (lo, hi) in vague else why, CAUTION))
    return sorted(out)


def not_covered(img: FirmwareImage) -> list[str]:
    """What `where` does not search either, for reasons that have nothing to do with protection."""
    out = ["partition d000 (end marker)"] if img.has_part(END_MARKER) else []
    read = {p.label() for p in img.loose}
    out += [f"partition {q['id']} (its length is not in the partition table)" for q in img.quirks if q["kind"] != "placeholder" and q["id"] not in read]
    return [*out, "bytes that belong to no partition"]


# -- registers ----------------------------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _registers() -> tuple[tuple[int, int, str, str], ...]:
    """(start, end, plain words, grade) for every closed register range, the ordinary mailbox apart."""
    out: list[tuple[int, int, str, str]] = []
    for r in protected.register_refusals():
        if r.unresolved:
            out.append((r.start, r.end, "HDMI and DisplayPort input registers, not worked out", CAUTION))
        elif r.start <= STANDBY_MAILBOX[0] and STANDBY_MAILBOX[1] <= r.end:
            words = "registers for HDCP messages"
            out += [(r.start, STANDBY_MAILBOX[0], words, COPY), (*STANDBY_MAILBOX, "standby processor's mailbox, in one block with the HDCP messages", CAUTION),
                    (STANDBY_MAILBOX[1], r.end, words, COPY)]
        else:
            out.append((r.start, r.end, "registers that start or signal the secure processor", COPY))
    return tuple(out)


def register(value: int) -> tuple[str, str] | None:
    """(plain words, grade) of a closed register, given as a handle or as its address; None for an open one."""
    handles = [value]
    if REGISTERS <= value < REGISTERS_END:
        pair = (value - REGISTERS) // 4 * 2
        handles = [pair, pair + 1]
    found = [(what, grade) for lo, hi, what, grade in _registers() if any(lo <= h < hi for h in handles)]
    return min(found, key=lambda f: f[1] != COPY, default=None)


# -- blanking -----------------------------------------------------------------------------------------------------------------


def blank(app: bytes, areas: Iterable[Area]) -> bytes:
    """The application with its closed areas set to zero."""
    out = bytearray(app)
    for a in areas:
        if a.space == APPLICATION:
            out[a.start : a.end] = bytes(a.size)
    return bytes(out)


def at(areas: Iterable[Area], space: str, start: int, end: int | None = None) -> Area | None:
    """The first area of `space` that `[start, end)` touches (one byte without `end`)."""
    end = start + 1 if end is None else end
    return next((a for a in areas if a.space == space and start < a.end and a.start < end), None)


# -- saying so ----------------------------------------------------------------------------------------------------------------


def _bytes(areas: Iterable[Area]) -> int:
    """Bytes in all, an overlap counted once."""
    total, reached = 0, {}
    for a in sorted(areas):
        lo = max(a.start, reached.get(a.space, 0))
        total += max(a.end - lo, 0)
        reached[a.space] = max(a.end, lo)
    return total


def _count(n: int, noun: str) -> str:
    return f"{n:,} {noun}{'' if n == 1 else 's'}"


def summary(areas: Sequence[Area]) -> str:
    """One line: how many areas, how large, and how many of each grade."""
    if not areas:
        return "nothing left out: no protected area is recorded for the application of this file. That does not prove it has none"
    grades = Counter(a.grade for a in areas)
    parts = ", ".join(f"{grades[g]} {g} ({GRADES[g]})" for g in GRADES if grades[g])
    return f"{_count(len(areas), 'area')} left out, {_count(_bytes(areas), 'byte')}: {parts}"


def tail(areas: Sequence[Area]) -> str:
    """What to add to every "not found"."""
    if not areas:
        return ""
    return f". {_count(len(areas), 'area')} {'was' if len(areas) == 1 else 'were'} left out and not searched, so it may still be in the file"


def table(areas: Sequence[Area], base: int | None = None) -> Table:
    def place(a: Area, address: int) -> str:
        return f"{address + base:#x}" if base is not None and a.space == APPLICATION else f"{address:#x}"

    return Table(["in", "from", "to", "bytes", "grade", "what it is"], [[a.space, place(a, a.start), place(a, a.end), a.size, a.grade, a.what] for a in areas])


def show(rep: Report, areas: Sequence[Area], base: int | None = None, label: str = "") -> list[dict[str, Any]]:
    """Put the left-out areas into a report: one finding, one table. Returns the rows for its JSON data."""
    before = f"{label}: " if label else ""
    rep.add("info", "left-out", before + summary(areas), "[C]")
    if areas:
        rep.section(f"{before}Left out by mstarfw").tables.append(table(areas, base))
    return [a.as_dict(base) for a in areas]


def announce(areas: Sequence[Area], base: int | None = None, label: str = "") -> list[str]:
    """The same as lines of text, for a command that prints its result itself."""
    before = f"{label}: " if label else ""
    shift = base or 0
    return [before + summary(areas)] + [f"  {a.space} {a.start + (shift if a.space == APPLICATION else 0):#x}-{a.end + (shift if a.space == APPLICATION else 0):#x}  "
                                        f"{a.sentence()}" for a in areas]


def count_uses(found: Iterable[tuple[str, str]]) -> list[dict[str, Any]]:
    """Dropped references, counted by what they refer to: rows for the JSON data."""
    counts = Counter(found)
    return [{"uses": n, "grade": grade, "what": what} for (what, grade), n in sorted(counts.items(), key=lambda i: (-i[1], i[0]))]


def uses_text(rows: Sequence[dict[str, Any]], where: str = "", noun: str = "use of left-out places", nouns: str = "uses of left-out places") -> str:
    total = sum(r["uses"] for r in rows)
    return (f"{total:,} {noun if total == 1 else nouns} {'is' if total == 1 else 'are'} not listed{where}: "
            + "; ".join(f"{r['uses']:,} {r['grade']} ({r['what']})" for r in rows))


__all__ = ["APPLICATION", "CAUTION", "COPY", "FILE", "GRADES", "Area", "application", "at", "blank", "announce", "boot", "count_uses", "not_covered", "of_file",
           "of_image", "partition_words", "partitions", "register", "show", "summary", "table", "tail", "uses_text"]
