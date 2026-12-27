"""EDID blocks found inside firmware: find, parse and summarise. Offline and read only; nothing is written.

An EDID base block is 128 bytes: header `00 FF FF FF FF FF FF 00`, PNP manufacturer id (3 letters in 15 bits, big
endian), product code, serial, week and year, version, size, descriptors, extension count and a checksum byte that
makes the block sum to 0 mod 256 [C: VESA E-EDID]. KTC and Cooler Master keep their EDID templates in the raw
partition 010f, 14 and 15 blocks found by this scan [C].
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAGIC = b"\x00\xff\xff\xff\xff\xff\xff\x00"


@dataclass
class Timing:
    pixel_clock_khz: int
    h_active: int
    v_active: int
    h_blank: int
    v_blank: int

    @property
    def refresh_hz(self) -> float:
        total = (self.h_active + self.h_blank) * (self.v_active + self.v_blank)
        return round(self.pixel_clock_khz * 1000 / total, 2) if total else 0.0

    def as_dict(self) -> dict:
        return {"pixel_clock_khz": self.pixel_clock_khz, "mode": f"{self.h_active}x{self.v_active}@{self.refresh_hz}"}


@dataclass
class Edid:
    offset: int
    manufacturer: str
    product: int
    serial: int
    week: int
    year: int
    version: str
    width_cm: int
    height_cm: int
    extensions: int
    checksum_ok: bool
    name: str | None = None
    serial_text: str | None = None
    timings: list[Timing] = field(default_factory=list)
    length: int = 128
    index: int | None = None  # position among the checksum-valid blocks of one scan (set by commands/edid)
    region: str = ""  # which scanned region the offset is relative to (set by image/edidscan), "" for a plain buffer

    def as_dict(self) -> dict:
        return {"offset": self.offset, "manufacturer": self.manufacturer, "product": f"{self.product:#06x}",
                "serial_class": serial_class(self.serial, self.serial_text), "week": self.week, "year": self.year, "version": self.version, "size_cm": [self.width_cm, self.height_cm],
                "extensions": self.extensions, "length": self.length, "checksum_ok": self.checksum_ok, "name": self.name,
                "timings": [t.as_dict() for t in self.timings], **({"region": self.region} if self.region else {}), **({"index": self.index} if self.index is not None else {})}


def serial_class(serial: int, text: str | None) -> dict:
    """What kind of serial a block carries, without the value: class, and a shape mask (9 digit, A letter, other kept)."""
    s = text or ""
    shape = "".join("9" if c.isdigit() else "A" if c.isalpha() else c for c in s)
    if not s and serial == 0:
        cls = "none"
    elif (s and (set(s) <= {"0"} or len(set(s)) == 1)) or (not s and serial in (1, 0x01010101, 0x12345678, 0xFFFFFFFF)):
        cls = "placeholder"
    else:
        cls = "value"  # a census upgrades this to "template" when several images share it, else "looks unique"
    return {"class": cls, "shape": shape, "has_int": serial != 0, "has_text": bool(s)}


def _text(d: bytes) -> str:
    """Decode a descriptor text field. NUL bytes (an unset field, as in the Dell UP3218K's DELL UP2715K template entry) are
    dropped rather than kept as literal control characters, so an all-zero field comes out empty, like no text at all."""
    return d.split(b"\n")[0].decode("ascii", "replace").replace("\x00", "").strip()


def parse(block: bytes, offset: int = 0) -> Edid:
    """Parse one base block (at least 128 bytes). Raises ValueError when the header is wrong."""
    if len(block) < 128 or block[:8] != MAGIC:
        raise ValueError("not an EDID base block")
    m = int.from_bytes(block[8:10], "big")
    mfg = "".join(chr(64 + (m >> s & 31)) if 1 <= (m >> s & 31) <= 26 else "?" for s in (10, 5, 0))
    e = Edid(offset=offset, manufacturer=mfg, product=int.from_bytes(block[10:12], "little"),
             serial=int.from_bytes(block[12:16], "little"), week=block[16], year=block[17] + 1990,
             version=f"{block[18]}.{block[19]}", width_cm=block[21], height_cm=block[22], extensions=block[126],
             checksum_ok=sum(block[:128]) % 256 == 0)
    for i in range(54, 126, 18):
        d = block[i : i + 18]
        clock = int.from_bytes(d[0:2], "little") * 10
        if clock:
            e.timings.append(Timing(clock, d[2] | (d[4] >> 4) << 8, d[5] | (d[7] >> 4) << 8,
                                    d[3] | (d[4] & 15) << 8, d[6] | (d[7] & 15) << 8))
        elif d[3] == 0xFC:
            e.name = _text(d[5:18])
        elif d[3] == 0xFF:
            e.serial_text = _text(d[5:18])
    e.length = 128 * (1 + e.extensions)
    return e


def find(data: bytes, limit: int = 256) -> list[Edid]:
    """Every EDID base block in `data`, in file order (header match plus a parse; checksum_ok says whether it adds up)."""
    out, p = [], data.find(MAGIC)
    while p >= 0 and len(out) < limit:
        if p + 128 <= len(data):
            try:
                out.append(parse(data[p : p + 128], p))
            except ValueError:
                pass
        p = data.find(MAGIC, p + 1)
    return out


def summary(edids: list[Edid], valid_only: bool = True) -> list[dict]:
    """One row per distinct (manufacturer, product, year, week, name, first timing): count and offsets.

    With `valid_only` (the default) blocks whose checksum fails are left out: they are false header matches (one such
    block in each of the KTC and Cooler Master images, a run of data that happens to start with the header)."""
    rows: dict[tuple, dict] = {}
    for e in edids:
        if valid_only and not e.checksum_ok:
            continue
        key = (e.manufacturer, e.product, e.year, e.week, e.name, e.timings[0].as_dict()["mode"] if e.timings else None)
        r = rows.setdefault(key, {**e.as_dict(), "count": 0, "offsets": [], "indexes": []})
        r["count"] += 1
        r["offsets"].append(e.offset)
        if e.index is not None:
            r["indexes"].append(e.index)
    return list(rows.values())
