"""A copy of an EDID without what identifies one unit: serial numbers, container ids, free texts and the week of making.

`scrub(blob)` walks every block and knows each part it passes on. A part it does not know is refused by name, because it may
hold a serial number; only the maker's own descriptors in the base block are blanked instead. Everything else keeps its bytes; only the checksums are made right again. `verify(blob, result, copy)`
looks at the finished copy afresh. Pure functions over bytes. No message and no field that is meant for printing holds a
blanked value: `Scrubbed.secrets` has them for the search in `verify` and stays inside the program.

Field places [C]: VESA E-EDID 1.4, CTA-861, DisplayID 1.3 and 2.0, and Microsoft's block for special displays (container id).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mstarfw.core.errors import RefusedError
from mstarfw.formats import edid as base
from mstarfw.formats import edid_full as full

PADDING = {0x00, 0x0A, 0x0D, 0x20}
DESCRIPTORS_KEPT = {0xF7, 0xF8, 0xF9, 0xFA, 0xFB, 0xFC, 0xFD}  # timings, colour, name, range limits
VENDORS_KEPT = {"000C03", "C45DD8", "00001A"}  # HDMI, HDMI Forum, AMD FreeSync
VIDEO_VENDORS_KEPT = {"90848B", "00D046"}  # HDR10+, Dolby Vision
MICROSOFT, VESA = "CA125C", "3A0292"
CTA_EXT_UNDEFINED = {3, 4}  # reserved numbers: the standard gives them no contents
BLOCK_COUNT = b"\xe2\x78"  # CTA data block in which HDMI 2.1 gives the real number of extension blocks


@dataclass
class Scrubbed:
    data: bytearray
    blanked: list[dict] = field(default_factory=list)  # {"block", "kind", "place"}: no values
    changed: set[int] = field(default_factory=set)  # offsets that may differ from the input
    names: list[str] = field(default_factory=list)  # product names, which stay in the copy
    notes: list[str] = field(default_factory=list)
    secrets: list[bytes] = field(default_factory=list, repr=False)  # never print

    def blank(self, start: int, end: int, kind: str, place: str, fill: bytes | None = None) -> None:
        new = fill if fill is not None else bytes(end - start)
        self.changed.update(range(start, end))
        if self.data[start:end] != new:
            self.data[start:end] = new
            self.blanked.append({"block": start // 128, "kind": kind, "place": place})

    def serial_number(self, at: int, place: str) -> None:
        value = int.from_bytes(self.data[at : at + 4], "little")
        if base.serial_class(value, None)["class"] == "value":
            forms = [str(value).encode(), f"{value:x}".encode()]
            raw = bytes(self.data[at : at + 4])
            self.secrets += [f for f in forms if len(f) >= 5] + ([raw, raw[::-1]] if len(raw.replace(b"\0", b"")) >= 3 else [])
        self.blank(at, at + 4, "serial number", place)

    def text(self, start: int, end: int, kind: str, place: str, fill: bytes) -> None:
        for part in bytes(self.data[start:end]).replace(b"\0", b"\n").split(b"\n"):
            value = part.strip()
            if kind == "serial text" and len(value) >= 4 and base.serial_class(0, value.decode("latin-1"))["class"] == "value":
                self.secrets.append(value)
        self.blank(start, end, kind, place, fill)

    def week(self, at: int, place: str) -> None:
        if self.data[at] != 0xFF:  # 255 is no week: it says that the year is the model year
            self.blank(at, at + 1, "week of making", place)

    def padding(self, start: int, end: int, place: str) -> None:
        """Bytes without a meaning: anything but zero in them is blanked."""
        if any(self.data[start:end]):
            self.blank(start, end, "bytes in unused space", place)

    def name(self, raw: bytes) -> None:
        self.names.append("".join(chr(c) for c in raw if 32 <= c < 127).strip())


def _refuse(block: int, what: str) -> RefusedError:
    return RefusedError(f"block {block}: {what}: it may identify the monitor, so no copy is made")


def _descriptor(s: Scrubbed, at: int, place: str) -> None:
    """One 18-byte descriptor that is not a timing (base block, or after the data blocks of a CTA-861 block)."""
    d = bytes(s.data[at : at + 18])
    tag = d[3]
    if not any(d[:5]) and not set(d) - PADDING:
        return
    if tag < 0x10 and at < 128 and not d[2]:  # the maker's own, common in laptop panels: never decoded; the tag stays
        s.blank(at + 4, at + 18, "maker's own descriptor", place)
        return
    if d[2] or (tag not in DESCRIPTORS_KEPT and tag not in (0x10, 0xFE, 0xFF)):
        raise _refuse(at // 128, f"{place} is of unknown type {tag:#04x}")
    if tag == 0xFF:
        s.text(at + 5, at + 18, "serial text", place, b"\n" + b" " * 12)
    elif tag == 0xFE:
        s.text(at + 5, at + 18, "free text", place, b"\n" + b" " * 12)
    elif tag == 0x10:
        s.padding(at + 4, at + 18, f"{place} (unused)")
    elif tag == 0xFC:
        text, _, rest = d[5:].partition(b"\n")
        s.name(text)
        if set(rest) - PADDING:
            s.blank(at + 18 - len(rest), at + 18, "bytes after the end of a text", f"{place} (model name)", b" " * len(rest))
    elif tag == 0xFD and d[10] in (0, 1) and set(d[11:]) - PADDING:
        s.blank(at + 11, at + 18, "bytes in unused space", f"{place} (range limits)", b"\n" + b" " * 6)


def _microsoft(s: Scrubbed, start: int, end: int, block: int) -> None:
    """Maker number (3), version, use, container id (16)."""
    if end - start != 21:
        raise _refuse(block, f"Microsoft data block of unexpected length {end - start}")
    s.blank(start + 5, end, "container id", "Microsoft data block")


def _cta_data(s: Scrubbed, i: int, end: int, block: int) -> None:
    while i < end:
        tag, n = s.data[i] >> 5, s.data[i] & 31
        p, stop = i + 1, i + 1 + n
        if stop > end:
            raise _refuse(block, "a CTA-861 data block runs past its end")
        if tag == 3 and n >= 3:
            oui = bytes(s.data[p : p + 3])[::-1].hex().upper()
            if oui == MICROSOFT:
                _microsoft(s, p, stop, block)
            elif oui not in VENDORS_KEPT:
                raise _refuse(block, f"unknown CTA-861 data block of maker {oui}")
        elif tag == 7 and n:
            ext = s.data[p]
            if ext == 1:
                oui = bytes(s.data[p + 1 : min(p + 4, stop)])[::-1].hex().upper()
                if oui not in VIDEO_VENDORS_KEPT:
                    raise _refuse(block, f"unknown CTA-861 video data block of maker {oui or 'without number'}")
            elif ext not in full.CTA_EXT or ext in CTA_EXT_UNDEFINED:
                raise _refuse(block, f"unknown CTA-861 data block, extended type {ext}")
        elif tag not in (1, 2, 4, 5) and n:
            raise _refuse(block, f"unknown CTA-861 data block, type {tag}")
        i = stop


def _cta(s: Scrubbed, o: int, block: int) -> None:
    at = s.data[o + 2]
    if s.data[o + 1] not in (1, 2, 3) or at in (1, 2, 3) or at > 127 or (s.data[o + 1] < 3 and at > 4):
        raise _refuse(block, "CTA-861 block of unknown revision or layout")
    if at == 0:
        s.padding(o + 4, o + 127, "end of the CTA-861 block")
        return
    _cta_data(s, o + 4, o + at, block)
    i, k = o + at, 1
    while i + 18 <= o + 127 and any(s.data[i : i + 18]):
        if not (s.data[i] or s.data[i + 1]):
            _descriptor(s, i, f"descriptor {k} of the CTA-861 block")
        i, k = i + 18, k + 1
    if any(s.data[j] or s.data[j + 1] for j in range(i, o + 127 - 17, 18)):
        raise _refuse(block, "data after the last timing of the CTA-861 block")
    s.padding(i, o + 127, "end of the CTA-861 block")


def _product_id(s: Scrubbed, p: int, n: int, block: int) -> None:
    """Maker (3), product (2), serial number (4), week, year, length of the name, name."""
    if n < 12 or n != 12 + s.data[p + 11]:
        raise _refuse(block, "DisplayID product identification of unexpected length")
    s.serial_number(p + 5, "DisplayID product identification")
    s.week(p + 9, "DisplayID product identification")
    if n > 12:
        s.name(bytes(s.data[p + 12 : p + n]))


def _displayid(s: Scrubbed, o: int, block: int) -> None:
    ver, size = s.data[o + 1], s.data[o + 2]
    if ver >> 4 not in (1, 2) or size > 121:
        raise _refuse(block, "DisplayID block of unknown version or length")
    tags = full.DID2_TAGS if ver >= 0x20 else full.DID_TAGS
    i, end = o + 5, o + 5 + size
    if sum(s.data[o + 1 : end + 1]) % 256:
        raise RefusedError(f"block {block}: the checksum of the DisplayID section is wrong: no copy is made")
    while i + 3 <= end and any(s.data[i : i + 3]):
        tag, n = s.data[i], s.data[i + 2]
        p, stop = i + 3, i + 3 + n
        kind = tags.get(tag)
        if stop > end:
            raise _refuse(block, "a DisplayID data block runs past its end")
        if kind is None:
            raise _refuse(block, f"unknown DisplayID {ver >> 4}.{ver & 15} data block, type {tag:#04x}")
        if kind == "product-id":
            _product_id(s, p, n, block)
        elif kind == "serial-text":
            s.text(p, stop, "serial text", "DisplayID serial number", b" " * n)
        elif kind == "ascii-string":
            s.text(p, stop, "free text", "DisplayID text", b" " * n)
        elif kind == "container-id":
            s.blank(p, stop, "container id", "DisplayID container id")
        elif kind == "tiled-topology":  # the last four bytes: serial number, shared by the tiles of one monitor
            if n != 22:
                raise _refuse(block, "DisplayID tile description of unexpected length")
            s.serial_number(p + 18, "DisplayID tile description")
        elif kind == "cta-data":
            _cta_data(s, p, stop, block)
        elif kind == "vendor":
            oui = bytes(s.data[p : min(p + 3, stop)]).hex().upper()
            if MICROSOFT in (oui, bytes.fromhex(oui)[::-1].hex().upper()):
                _microsoft(s, p, stop, block)
            elif oui != VESA or n > 7:
                raise _refuse(block, f"unknown DisplayID data block of maker {oui or 'without number'}")
        i = stop
    s.padding(i, end, "end of the DisplayID section")
    s.padding(end + 1, o + 127, "end of the DisplayID block")
    s.changed.add(end)
    s.data[end] = -sum(s.data[o + 1 : end]) % 256


def _extensions(blob: bytes) -> tuple[int, str | None]:
    """How many extension blocks the file must hold, and a note. HDMI 2.1 can announce more than the base block does."""
    n, have = blob[126], len(blob) // 128 - 1
    if n and have >= 1 and blob[128] == 2 and blob[130] >= 7 and blob[132:134] == BLOCK_COUNT:
        real = blob[134]
        if have == real:
            return real, None
        if have == n:
            return n, f"the EDID announces {real} extension blocks for HDMI 2.1; the file holds {n}"
    return n, None


def scrub(blob: bytes) -> Scrubbed:
    """The copy of `blob`, with a list of what was blanked. Refuses a file that is damaged or has a part it does not know."""
    whole = len(blob) >= 128 and len(blob) % 128 == 0 and blob[:8] == base.MAGIC
    want, note = _extensions(blob) if whole else (0, None)
    if not whole or len(blob) < 128 * (1 + want):
        full.read_file(blob)  # raises, with its own words for a short file, a wrong header and a wrong length
    if len(blob) != 128 * (1 + want):
        raise RefusedError(f"wrong length: {len(blob)} bytes, but the EDID announces {want} extension block(s), {128 * (1 + want)} bytes in all")
    for k in range(1 + want):
        if not full.checksum_ok(blob[128 * k : 128 * (k + 1)]):
            raise RefusedError(f"block {k}: wrong checksum: the file is damaged, no copy is made")
    if blob[18] != 1 or blob[19] > 4:
        raise _refuse(0, f"unknown EDID version {blob[18]}.{blob[19]}")
    s = Scrubbed(bytearray(blob), notes=[note] if note else [])
    s.serial_number(12, "serial number field")
    s.week(16, "date field")
    for n, at in enumerate(range(54, 126, 18), 1):
        if not (blob[at] or blob[at + 1]):
            _descriptor(s, at, f"descriptor {n}")
    present = {blob[128 * k] for k in range(1, 1 + want)}
    for k in range(1, 1 + want):
        o = 128 * k
        if blob[o] == 0x02:
            _cta(s, o, k)
        elif blob[o] == 0x70:
            _displayid(s, o, k)
        elif blob[o] != 0xF0 or set(blob[o + 1 : o + 127]) - present - {0}:  # a block map lists the types of the others
            raise _refuse(k, f"unknown extension block, type {blob[o]:#04x}")
    for k in range(1 + want):
        s.changed.add(128 * k + 127)
        s.data[128 * k : 128 * (k + 1)] = full.fix_checksum(bytes(s.data[128 * k : 128 * (k + 1)]))
    return s


def facts(blob: bytes) -> dict:
    """The decode of every block in `blob`, also of those that only HDMI 2.1 announces."""
    b = bytearray(blob)
    b[126] = len(b) // 128 - 1
    return full.decode(full.fix_checksum(bytes(b[:128])) + bytes(b[128:]))


def verify(blob: bytes, result: Scrubbed, copy: bytes) -> dict:
    """Check the finished `copy`, as read back, against the original. Returns its decode; refuses when anything is off."""
    if len(copy) != len(blob) or any(a != b and i not in result.changed for i, (a, b) in enumerate(zip(blob, copy))):
        raise RefusedError("the finished copy differs from the original outside the blanked fields")
    again = scrub(copy)
    if again.blanked or full.decode(copy)["serial"]["class"] != "none":
        raise RefusedError("the finished copy still has a field that can identify the monitor")
    low = copy.lower()
    for value in result.secrets:
        at = low.find(value.lower())
        if at >= 0:
            raise RefusedError(f"the serial number also occurs in block {at // 128} at byte {at % 128}, in a part that would stay: no copy is made")
    before, after = facts(blob), facts(copy)
    if full.fingerprint_fields(before) != full.fingerprint_fields(after) or before["year"] != after["year"]:
        raise RefusedError("the finished copy describes another picture than the original")
    if not after["all_checksums_ok"]:
        raise RefusedError("the finished copy has a wrong checksum")
    return after
