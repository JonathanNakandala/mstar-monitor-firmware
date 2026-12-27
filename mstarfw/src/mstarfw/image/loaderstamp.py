"""The sboot (first-stage loader) version stamp: a 32-byte record that fingerprints the loader family. Pure, read only.

Format(identical in six images) [C]:

    +0   4  tag        "MSVC"                                   [C]
    +4   2  type       "00"                                     [C] meaning of the value [U]
    +6   4  id         "00S3"                                   [C] meaning of the value [U]
    +10  1  reserved   0x00                                     [C]
    +11  4  version    "SBT_" (loader kind)                     [C]
    +15  6  date       "YYMMDD" literally, never filled in      [C] the build date is not recorded [I]
    +21  8  changelist ASCII digits, "00536735" in all seen     [C] hand-set and stale, a family fingerprint, not a build id [I]
    +29  3  reserve    "000"                                    [C]

The primary copy ends the padded sboot just before the chunk header (0xffe0 with the header at 0x10000, 0x1ffe0
with it at 0x20000) [C]; where the header is not directly after the sboot (LG: header 0x11000, stamp 0xffe0) a
bounded scan of the first `PRIMARY_SCAN` bytes finds it [I]. Further copies inside the application region
(an embedded bootloader image, purpose unverified [U]) are reported as `copies`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

STAMP_LEN = 32
PRIMARY_SCAN = 0x40000
_PATTERN = re.compile(rb"MSVC[0-9A-Za-z]{2}[0-9A-Za-z]{4}\x00[A-Z_]{4}[0-9A-Za-z]{6}([0-9]{8})[0-9]{3}", re.S)
_ASCII = re.compile(rb"[ -~]*")


@dataclass(frozen=True)
class LoaderStamp:
    offset: int
    type: str
    id: str
    version: str
    date: str
    changelist: str
    reserve: str
    raw: str  # the 31 printable bytes plus the NUL shown as "."
    copies: tuple[int, ...] = ()
    anchor: str = "scan"  # header-relative | scan

    def as_dict(self) -> dict:
        return {"offset": self.offset, "type": self.type, "id": self.id, "version": self.version, "date": self.date,
                "changelist": self.changelist, "reserve": self.reserve, "raw": self.raw, "anchor": self.anchor,
                "copies": list(self.copies)}


def parse_stamp(rec: bytes, offset: int = 0) -> LoaderStamp | None:
    """Parse exactly 32 bytes; None when it is not a stamp."""
    if len(rec) != STAMP_LEN or not _PATTERN.fullmatch(rec):
        return None
    s = rec.decode("ascii", "replace")
    return LoaderStamp(offset, s[4:6], s[6:10], s[11:15], s[15:21], s[21:29], s[29:32], s.replace("\x00", "."))


def find_loader_stamp(data: bytes, header_at: int | None = None) -> LoaderStamp | None:
    """Locate the stamp: just before `header_at` when given, else the first match in the first PRIMARY_SCAN bytes.

    Later matches anywhere in the file are listed as `copies`.
    """
    hits = [m.start() for m in _PATTERN.finditer(data)]
    if not hits:
        return None
    primary, anchor = None, "scan"
    if header_at is not None and header_at - STAMP_LEN in hits:
        primary, anchor = header_at - STAMP_LEN, "header-relative"
    else:
        early = [h for h in hits if h < PRIMARY_SCAN]
        if early:
            primary = early[0]
    if primary is None:
        return None
    st = parse_stamp(data[primary : primary + STAMP_LEN], primary)
    if st is None:
        return None
    return LoaderStamp(**{**st.__dict__, "anchor": anchor, "copies": tuple(h for h in hits if h != primary)})
