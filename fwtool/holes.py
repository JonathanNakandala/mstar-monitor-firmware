"""The flash ranges a dump loader leaves blank (dell_dump.HOLES: Secure R2 and part of the PM code of both banks),
and the two rules that keep a write from erasing them.

1. No sector that overlaps such a range is ever erased or programmed, whatever an image holds there. This is
   independent of the layout policy, so no policy edit or opt-in can open these sectors.
2. An image in which such a range is blank is a holed image, not a picture of a chip: it is refused as the
   base, target or backup of anything written to a real chip, as E0 evidence, and as the source of a full
   image for a programmer.

The bytes of the ranges are only compared with 0xFF, never copied, printed or hashed.
"""

from collections.abc import Iterable, Mapping

from .dell_dump import HOLES, PM_BANKS

from . import layout

# What a holed image holds as 0xFF. The last 7 bytes of each PM range are not blank there: the loader
# rebuilds them (the head of bank-switch stub 0, copied from stub 1), so they are left out of the test.
_REBUILT = 7
BLANKED: tuple[tuple[int, int], ...] = tuple(
    (start, end - _REBUILT if any(bank <= start < bank + 0x10000 for bank in PM_BANKS) else end)
    for start, end in HOLES)


def blank_ranges(image: bytes) -> list[tuple[int, int]]:
    """The ranges of BLANKED that hold nothing but 0xFF in `image`."""
    return [(a, b) for a, b in BLANKED if image[a:b] == b"\xff" * (b - a)]


def image_refusal(images: Mapping[str, bytes]) -> str | None:
    """Why one of the named images may not stand for a chip, or None."""
    for name, image in images.items():
        if blank := blank_ranges(image):
            return (f"the {name} image is holed: {', '.join(f'{a:#x}-{b:#x}' for a, b in blank)} is blank, as a "
                    "dump loader leaves it. Writing it would erase Secure R2 or PM code; use a whole read of the chip")
    return None


def sector_refusal(sectors: Iterable[int]) -> str | None:
    """Why these 4 KB sectors may not be written, or None."""
    for sector in sectors:
        for start, end in HOLES:
            if sector < end and sector + layout.SECTOR > start:
                return (f"sector {sector:#x} may not be written: it overlaps {start:#x}-{end:#x}, which dumps do "
                        "not carry (Secure R2 / PM code); nothing here can preserve it")
    return None
