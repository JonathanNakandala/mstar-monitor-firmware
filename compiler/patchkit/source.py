"""The firmware file that the emulator-only checks (patch.py, firmware/recipes) read: a full dump, or Dell's update file.

The update file is the beginning of the flash, with the same program in it. Behind it the chip is blank, in the
one dump that was compared. So the 16 MiB made here from the update file are the same bytes as those from an unchanged dump. The callers compare the
program's checksum in both cases.

Not for anything that will be written to a monitor: those tools need the full dump of that monitor and do not use this file.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import flashfit  # noqa: E402

DUMP = flashfit.DUMP
UPDATE = DUMP.with_name("up2718q.dat")
BLANK_TO = 0x2D0000  # behind the end of the update: 0xFF up to here, then zeros
UPDATE_SHA256 = "83ee79e69bf3fbb952081537a265cca831997b4456a8803501d3c2ab6d37fccd"  # of what read() gives for it
WANTED = (f"Needed is a file of the Dell UP2718Q with the program M2T102: Dell's update file as firmware-library/{UPDATE.name}, "
          f"or a full dump of your own monitor as firmware-library/{DUMP.name} (docs/firmware-files.md)")


class SourceError(Exception):
    pass


def find() -> Path:
    """The dump if there is one, else the update file."""
    for path in (DUMP, UPDATE):
        if path.is_file():
            return path
    raise SourceError(f"there is no firmware file. {WANTED}")


def read(path: Path) -> bytes:
    """16 MiB as in the flash, without the places that flashfit.HOLES names: they are never read and stay 0xFF."""
    size = path.stat().st_size
    if path != UPDATE:
        if size < flashfit.DUMP_SIZE:
            raise SourceError(f"{path.name} has {size:,} bytes and is not a full dump of 16 MiB. {WANTED}")
        return flashfit.read_dump(path)
    image = b""
    if flashfit.HEAD_END < size < BLANK_TO:
        image = flashfit.read_dump(path, size).ljust(BLANK_TO, b"\xff").ljust(flashfit.DUMP_SIZE, b"\0")
    if hashlib.sha256(image).hexdigest() != UPDATE_SHA256:
        raise SourceError(f"{path.name} is not Dell's update file with the program M2T102. {WANTED}")
    return image


def program(path: Path, image: bytes) -> bytes:
    """The unpacked program of `image`, which was read from `path`. The caller compares its checksum."""
    from mstarfw.image.model import FirmwareImage

    try:
        app = FirmwareImage.parse(image).app
    except Exception as e:  # noqa: BLE001  whatever a foreign file does to the parser, the file is what is wrong
        raise SourceError(f"{path.name} cannot be read as firmware ({type(e).__name__}: {e}). {WANTED}") from e
    if app is None:
        raise SourceError(f"{path.name} holds no program. {WANTED}")
    return app.content
