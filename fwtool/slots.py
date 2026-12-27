"""The loader's dormant second-image path: a patched copy in free flash, stock as fallback.

Writing the slot itself only touches free flash. Pointing the loader at it means rewriting the
descriptor sector (below the write floor), so that sector is produced for an external programmer
and is never written by the ISP flasher. Never tried on hardware.
"""

import struct

from . import layout, loader_emu, module
from .checksums import crc32_boot
from .firmware import Descriptor, app_stream, le32

SLOT_DESCRIPTOR = layout.FREE_AREA
SLOT_MAGIC = layout.SLOT_MAGIC_AT
SLOT_PREFIX = layout.FREE_AREA + 0x1080  # ends below 4 MB; the mapping window is not tested
# desc+0x1c. Non-zero: the loader takes a 4 MiB window as given. Zero: it first reads the window size through the
# slot's start address, so a half-written start address is followed before it is checked.
FIXED_WINDOW = 1
# The sectors a power cut must not catch being erased while the slot is armed: the header, and the sector with the
# magic pointer the loader follows.
LIVE_SECTORS = (SLOT_DESCRIPTOR, layout.sector_of(SLOT_PREFIX + layout.SECOND_MAGIC_POINTER_AT))


class SlotError(Exception):
    pass


def add_second_slot(current: bytes, patched: bytes) -> bytes:
    """`current` plus a second slot holding the application of `patched`. The primary copy and
    the descriptor are untouched, so the result still boots the primary until it is armed."""
    for image in (current, patched):
        if image[layout.MODULE_AREA : layout.MODULE_AREA + 4] == module.MAGIC:
            raise SlotError("a module is installed where the slot goes: disarm and erase it first")
    desc = Descriptor.at(patched, layout.DESCRIPTOR)
    length = le32(patched, desc.prefix + layout.IMAGE_LENGTH_AT)
    end = SLOT_PREFIX + length
    if end > 0x400000:
        raise SlotError("the slot would pass 4 MB")
    copy = bytearray(patched[desc.prefix : desc.end])
    struct.pack_into("<I", copy, layout.SECOND_MAGIC_POINTER_AT, SLOT_MAGIC)
    header = bytearray(b"\xff" * layout.SECTOR)
    struct.pack_into("<8I", header, 0, SLOT_PREFIX, desc.load, desc.load_end, end, 0,
                     crc32_boot(bytes(copy)), 0, 0)
    struct.pack_into("<I", header, SLOT_MAGIC - SLOT_DESCRIPTOR, layout.SECOND_MAGIC)
    out = bytearray(current)
    out[SLOT_DESCRIPTOR : SLOT_DESCRIPTOR + layout.SECTOR] = header
    out[SLOT_PREFIX:end] = copy
    return bytes(out)


def update_second_slot(current: bytes, patched: bytes) -> bytes:
    """`current` with the slot's copy replaced by the application of `patched`, and the slot's header untouched.

    No sector in LIVE_SECTORS changes, so a power cut at any point leaves the primary or a whole slot. The header's
    CRC word stays right without any new forcing: the copy differs from `patched`'s primary only in the magic pointer,
    CRC-32 is linear, and `fwtool build` keeps the primary's CRC. So two builds of one base give copies with one CRC."""
    desc2 = Descriptor.at(current, SLOT_DESCRIPTOR)
    if le32(current, SLOT_MAGIC) != layout.SECOND_MAGIC or desc2.prefix != SLOT_PREFIX:
        raise SlotError("there is no slot to update: write one with add_second_slot")
    desc = Descriptor.at(patched, layout.DESCRIPTOR)
    length = le32(patched, desc.prefix + layout.IMAGE_LENGTH_AT)
    if (SLOT_PREFIX + length, desc.load, desc.load_end) != (desc2.end, desc2.load, desc2.load_end):
        raise SlotError("the new application needs another header (length or load address)")
    copy = bytearray(patched[desc.prefix : desc.end])
    struct.pack_into("<I", copy, layout.SECOND_MAGIC_POINTER_AT, SLOT_MAGIC)
    if crc32_boot(bytes(copy)) != desc2.crc:
        raise SlotError("the new application does not have the CRC-32 the slot's header holds: build it, and the "
                        "one in the slot, with `fwtool build` from one base")
    out = bytearray(current)
    out[SLOT_PREFIX : desc2.end] = copy
    for sector in LIVE_SECTORS:
        if out[sector : sector + layout.SECTOR] != current[sector : sector + layout.SECTOR]:
            raise SlotError(f"sector {sector:#x} would change: the loader follows it while the slot is armed, "
                            "so turn the slot off first")
    result = bytes(out)
    booted = loader_emu.boot(_armed(result))
    if booted.slot != "second" or booted.app != app_stream(patched).data:
        raise SlotError(f"the loader would not run the new application from the slot: {booted.reason}")
    return result


def _armed(image: bytes) -> bytes:
    out = bytearray(image)
    out[layout.DESCRIPTOR : layout.DESCRIPTOR + layout.SECTOR] = armed_descriptor_sector(image)
    return bytes(out)


def armed_descriptor_sector(image: bytes) -> bytes:
    """The 4 KB sector at 0x10000 with desc+0x18 pointing at the slot and desc+0x1c set (FIXED_WINDOW).
    EXTERNAL PROGRAMMER ONLY."""
    sector = bytearray(image[layout.DESCRIPTOR : layout.DESCRIPTOR + layout.SECTOR])
    struct.pack_into("<2I", sector, 0x18, SLOT_DESCRIPTOR, FIXED_WINDOW)
    return bytes(sector)


def arm(image: bytes) -> bytes:
    """Offline: the image as it would be after arming, checked to boot the second slot."""
    out = _armed(image)
    result = loader_emu.boot(out)
    if result.slot != "second":
        raise SlotError(f"the loader would not use the second slot: {result.reason}")
    return out


def slot_module_conflict(image: bytes) -> str | None:
    """Why `image` may not be written: it holds a module and a second slot, or a module and a
    descriptor pointing at the slot. The loader then silently boots the primary (seen in the
    emulator), so the chip would run without the slot the user thinks is armed.
    The slot's copy covers the module sector, so the two also share flash."""
    module_in = image[layout.MODULE_AREA : layout.MODULE_AREA + 4] == module.MAGIC
    slot_in = image[SLOT_MAGIC : SLOT_MAGIC + 4] == layout.SECOND_MAGIC.to_bytes(4, "little")
    armed = le32(image, layout.DESCRIPTOR + 0x18) == SLOT_DESCRIPTOR
    if module_in and armed:
        return "the target arms the second slot and holds a module: the loader would skip the slot"
    if module_in and slot_in:
        return "the target holds both a second slot and a module: they share flash and exclude each other"
    return None
