"""The boot loader's checks, transcribed from bootloader/bl_aeon_listing.txt 0x50c1..0x555e.

This emulates what the loader reads and compares. It does not emulate the DMA engine or the
flash mapping window.
"""

from dataclasses import dataclass

from . import layout
from .checksums import crc16_partition, crc32_boot
from .firmware import Descriptor, ImageError, inflate, le32, partitions

BASE_WINDOW = 0x20000


class WouldNotBoot(Exception):
    pass


@dataclass(frozen=True)
class BootResult:
    slot: str  # "primary" or "second"
    prefix: bytes
    app: bytes
    reason: str  # why the second slot was not used, or ""


def _second_slot(image: bytes, primary: Descriptor) -> tuple[Descriptor | None, str]:
    """0x50cd..0x5209. Every test that sends the loader to the primary descriptor."""
    if primary.second + 32 > len(image):
        return None, "second descriptor outside the chip"
    desc = Descriptor.at(image, primary.second)
    p = desc.prefix
    if p < BASE_WINDOW:
        return None, "prefix below 0x20000"
    window = 0x400000
    if not primary.second_window:
        if p + 0x200C > len(image):
            return None, "prefix outside the chip"
        window = int.from_bytes(image[p + 0x2008 : p + 0x200C], "big")
    if p >= BASE_WINDOW + window:
        return None, "prefix beyond the window"
    if not BASE_WINDOW <= desc.end < BASE_WINDOW + window:
        return None, "end outside the window"
    if p + layout.PREFIX_LENGTH > len(image):
        return None, "prefix outside the chip"
    pointer = le32(image, p + layout.SECOND_MAGIC_POINTER_AT)
    if pointer + 4 > len(image) or le32(image, pointer) != layout.SECOND_MAGIC:
        return None, "second-slot magic missing"
    if le32(image, p + layout.INFO_MAGIC_AT) != layout.INFO_MAGIC:
        return None, "image info magic missing"
    return desc, ""


def _marker(image: bytes, prefix: int) -> bool:
    at = prefix + layout.MARKER_AT
    return image[at : at + 3] == layout.MARKER


def boot(image: bytes) -> BootResult:
    primary = Descriptor.at(image, layout.DESCRIPTOR)
    second, reason = _second_slot(image, primary)
    slot, desc = ("second", second) if second else ("primary", primary)
    # On a CRC mismatch the loader reloads the primary descriptor and tries again, for ever.
    for _ in range(2):
        if not _marker(image, desc.prefix):
            raise WouldNotBoot("marker missing (the loader's other path is not emulated)")
        if crc32_boot(image[desc.prefix : desc.end]) == desc.crc:
            break
        if slot == "second":
            reason = "second-slot CRC mismatch"
        slot, desc = "primary", primary
    else:
        raise WouldNotBoot("CRC mismatch: the loader loops for ever")

    length = le32(image, desc.prefix + layout.IMAGE_LENGTH_AT)
    if desc.load_end - desc.load != length:
        raise WouldNotBoot("descriptor length and image info length disagree")
    stream = image[desc.prefix + layout.PREFIX_LENGTH : desc.prefix + length - 6]
    try:
        app, _ = inflate(stream)  # the real loader ignores the result and jumps anyway
    except ImageError as e:
        raise WouldNotBoot(str(e)) from e
    if len(app) != le32(image, desc.prefix + length - 6):
        raise WouldNotBoot("inflated length differs from the size field")
    return BootResult(slot, image[desc.prefix : desc.prefix + layout.PREFIX_LENGTH], app, reason)


def check_resources(image: bytes) -> None:
    """Checks the loader does not make, that the application may: partition streams and CRC-16,
    and the trailer CRC-32."""
    for part in partitions(image).values():
        if not part.compressed:
            continue
        end = part.address + part.length
        if crc16_partition(image[part.address : end - 2]) != int.from_bytes(image[end - 2 : end], "big"):
            raise WouldNotBoot(f"partition {part.id:04x} CRC-16 mismatch")
        inflate(image[part.address : end])
    if Descriptor.at(image, layout.DESCRIPTOR).second:
        return  # arming the second slot changes the descriptor the trailer CRC covers
    at = layout.TRAILER_CRC_AT
    if crc32_boot(image[:at]) != int.from_bytes(image[at : at + 4], "big"):
        raise WouldNotBoot("trailer CRC mismatch")
