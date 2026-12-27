"""What a file looks like when it is not an MStar image: a document, a package, another maker's firmware. Used by `guide`.

By the first bytes and by names a file states about itself. Only a file that is certainly something else is called "not
firmware"; everything else stays "unknown", because an encrypted or new firmware format looks like noise too.
"""

from __future__ import annotations

import re

LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"
# (offset, first bytes, what it is). Formats no monitor firmware starts with.
DOCUMENTS = ((0, b"%PDF", "a PDF document"), (0, b"\x89PNG\r\n\x1a\n", "a PNG picture"), (0, b"\xff\xd8\xff", "a JPEG picture"),
             (0, b"GIF8", "a GIF picture"), (4, b"ftyp", "a video or picture (MP4, MOV or HEIC)"), (0, b"RIFF", "a sound, video or WebP file"),
             (0, b"ID3", "an MP3 sound file"), (0, b"bplist", "a macOS settings file"), (0, b"SQLite format 3\0", "a database"))
PROGRAMS = ((b"\x7fELF", "a program (ELF), not a flash image"), (b"\xcf\xfa\xed\xfe", "a macOS program"), (b"\xca\xfe\xba\xbe", "a macOS program"))
# Packages `triage` does not open.
CLOSED_PACKAGES = ((b"MZ", "a Windows program, probably the maker's updater"), (b"Rar!", "a RAR archive"), (b"MSCF", "a Windows cabinet file"),
                   (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "a Windows installer (.msi) or an old Office document"), (b"\xfd7zXZ\0", "an XZ archive"),
                   (b"BZh", "a bzip2 archive"), (b"\x28\xb5\x2f\xfd", "a Zstandard archive"))
OTHER_MAKERS = ((re.compile(rb"RTD\d{4}"), "Realtek"), (re.compile(rb"Realtek"), "Realtek"), (re.compile(rb"NT68\d{3}"), "Novatek"),
                (re.compile(rb"Novatek"), "Novatek"), (re.compile(rb"STDP\d{4}"), "STMicroelectronics or MegaChips"))
MSTAR_NAME = re.compile(rb"MST9U\d?|MST\d{4}[A-Z]?")
FIRMWARE_NAME = re.compile(r"\.(bin|dat|upg|rom|img|fw|hex|isp)$", re.I)
_HEX_LINE = re.compile(rb":[0-9A-Fa-f]{10,}\s*$|S[0-37-9][0-9A-Fa-f]{8,}\s*$")
_CONTROL = re.compile(rb"[\x00-\x08\x0e-\x1a\x1c-\x1f\x7f]")


def is_dmg(data: bytes) -> bool:
    """A macOS disk image: with the trailer of the usual kinds, or a plain copy of a disk with a GUID partition table."""
    return data[-512:-508] == b"koly" or data[510:520] == b"\x55\xaaEFI PART"


def hex_text(data: bytes) -> bool:
    """Firmware written out as text (Intel HEX or Motorola S-records)."""
    lines = data[:4096].splitlines()[:8]
    return len(lines) > 1 and all(_HEX_LINE.match(x) for x in lines[:-1])


def _text(data: bytes) -> bool:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16").isprintable() or "\n" in data.decode("utf-16")
        except UnicodeDecodeError:
            return False
    if _CONTROL.search(data):
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def not_firmware(data: bytes) -> str | None:
    """What the file is when it is certainly not firmware or a package, else None."""
    if not data:
        return "an empty file"
    if data.startswith(LFS_PREFIX):
        return "a Git LFS pointer: a short text that stands for the real file, which was not downloaded"
    if data[0] in (0x00, 0xFF) and data.count(data[:1]) == len(data):
        return f"a blank chip: every byte is {data[0]:02X}. If you read this from a chip, the read failed or the chip is erased"
    for at, magic, what in DOCUMENTS:
        if data[at : at + len(magic)] == magic:
            return what
    if data[:4] == b"PK\x03\x04" and b"[Content_Types].xml" in data[:4096]:
        return "an Office document"
    for magic, what in PROGRAMS:
        if data.startswith(magic):
            return what
    if not hex_text(data) and _text(data):
        return "a web page" if data[:200].lstrip().lower().startswith((b"<!doctype html", b"<html")) else "a text file"
    return None


def closed_package(data: bytes) -> str | None:
    """A package that has to be opened with another program, else None."""
    if is_dmg(data):
        return "a macOS disk image"
    return next((what for magic, what in CLOSED_PACKAGES if data.startswith(magic)), None)


def other_maker(data: bytes) -> tuple[str, str] | None:
    """(maker, the name found) when the file names another maker's scaler chip, else None."""
    for pattern, maker in OTHER_MAKERS:
        if m := pattern.search(data):
            return maker, m.group().decode()
    return None


def mstar_name(data: bytes) -> str | None:
    m = MSTAR_NAME.search(data)
    return m.group().decode() if m else None
