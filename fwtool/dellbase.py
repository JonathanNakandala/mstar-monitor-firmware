"""Is this image the Dell firmware that a patch set was made for? Asked of the base before anything is built on it.

A patch set names the firmware, not the dump of one monitor. The base is then compared with that firmware in every place
where a build, a module or the start-up reads or writes. The checksums below were made from Dell's own update file.

Compared:
  * the start-up code with the descriptor, the partition table with the application (all of the range that the boot loader
    checks), and the partitions with menu texts and pictures: by SHA-256;
  * everything below the firmware checksum that Dell stores near the end: by that checksum. The content must fit it, and it
    must be the one of this firmware. This also covers the places in LEFT_OUT, for which nothing else is kept here;
  * the free flash that the loader, the second slot, the menu and the calibration use: it must hold zeros, as on a monitor
    that nothing of this project was written to. So a base with a module or a menu in it is refused.

Not compared, and carried over from the base as they are (MAY_DIFFER): places that no build changes.

A refusal names the place, never its content.
"""

import hashlib
from dataclasses import dataclass

from . import layout
from .checksums import crc32_boot
from .dell_dump import HOLES


@dataclass(frozen=True)
class Area:
    start: int
    end: int
    name: str
    sha256: str


@dataclass(frozen=True)
class Firmware:
    name: str
    areas: tuple[Area, ...]
    checksum: int  # the CRC-32 that Dell stores at layout.TRAILER_CRC_AT


# No checksum of these is kept: closed key and security code (a little more than dell_dump.HOLES), and the 8 bytes of
# partition d000. The four bytes before 0x15e478 belong to the area before it.
LEFT_OUT = ((0x012568, 0x012709), (0x022568, 0x022709), (0x15E478, 0x17E480), (0x2C2258, 0x2C2260))
assert all(any(a <= lo and hi <= b for a, b in LEFT_OUT) for lo, hi in HOLES)

UNUSED = (
    (layout.FREE_AREA, layout.NO_NEW_DATA[0], "free flash of the loader's module and the second slot"),
    (layout.CODE_COPIES[0], layout.CODE_COPIES[-1] + layout.CODE_COPY_BYTES, "free flash of the menu copies"),
    (*layout.CALIBRATION_AREA, "free flash of the calibration copies"),
)

MAY_DIFFER = (
    (0x2C2264, layout.FREE_AREA, "text and signature after the firmware checksum: not read at start-up, never written"),
    (layout.NO_NEW_DATA[0], layout.CODE_COPIES[0], "free flash nothing here uses, but for the page-write practice sector"),
    (layout.CALIBRATION_AREA[1], layout.FLASH_SIZE, "free flash nothing here uses, but for the test sector"),
)

M2T102 = Firmware("dell-up2718q/M2T102", (
    Area(0x000000, 0x012568, "start-up code and descriptor",
         "2b11828c2b59a6fdd258cbc02acb7879dbffa7e5af4b4e1552197755612bd7d8"),
    Area(0x012709, 0x022568, "standby code", "1463cb164bdfd1361bdaa6df8ad26bf85cee88e9df0627407128ca60806912bb"),
    Area(0x022709, 0x030000, "standby code", "480fd477b37981eb9c3f75c2e7d2716d09040f260edbdfd0b257be9bd4fac46d"),
    Area(0x030000, 0x15E478, "partition table and application",
         "d8966cf137cd96c5527d04a5fb6baa2fb032d3cd8c075e16030eb3f680e0b705"),
    Area(0x17E480, 0x2C2258, "menu texts and pictures",
         "d9be46183d22c0b24a2a62d63ae11bf9548dbad093f8b0f12aff100d2981e224"),
), 0x4781FDC6)

KNOWN = {f.name: f for f in (M2T102,)}


def problem(base: bytes, name: str) -> str | None:
    """Why `base` is not the firmware `name` with nothing added, or None."""
    firmware = KNOWN.get(name)
    if firmware is None:
        return f"the patch set was made for {name!r}, which this tool does not know"
    if len(base) != layout.FLASH_SIZE:
        return "the base must be a full 16 MB dump"
    wrong = [f"{a.start:#08x}-{a.end:#08x} ({a.name})" for a in firmware.areas
             if hashlib.sha256(memoryview(base)[a.start : a.end]).hexdigest() != a.sha256]
    wrong += [f"{start:#08x}-{end:#08x} ({why}: not empty)" for start, end, why in UNUSED if any(base[start:end])]
    at = layout.TRAILER_CRC_AT
    if int.from_bytes(base[at : at + 4], "big") != firmware.checksum:
        wrong.append(f"{at:#08x} (the stored firmware checksum)")
    if not wrong and crc32_boot(base[:at]) != firmware.checksum:
        wrong.append(f"somewhere in {', '.join(f'{a:#08x}-{b:#08x}' for a, b in LEFT_OUT)} (the firmware checksum does not fit)")
    if wrong:
        return f"the base is not an unchanged {name}. It differs at {'; '.join(wrong)}"
    return None
