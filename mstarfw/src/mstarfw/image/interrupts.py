"""The timer interrupt handler and the tick counter word of an unknown firmware (the library behind `mstarfw code interrupts`).

The search is Rust (`emulator-rs/crates/mstar-codescan`, `interrupts`). It reads the unpacked application and the start-up code in
front of it, where the exception entries are, with the areas that `mstarfw.image.leftout` closes blanked. It uses no address of any
monitor. Read only; nothing here prints.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from mstarfw.core import containers
from mstarfw.core.errors import UnsupportedError
from mstarfw.image import codescan, identify, leftout
from mstarfw.image.model import FirmwareImage


ENTRY = 0x500  # the timer's exception entry, in the start-up code
ENTRIES_CLOSED = ("the exception entries of the start-up code were not read: mstarfw leaves that area out, or it is empty. "
                  "The routine is looked for by what it does")


@dataclass(frozen=True)
class Candidate:
    address: int
    role: str  # entry | timer function
    likely: bool
    tick_word: int | None
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class Found:
    candidates: tuple[Candidate, ...]  # the best first
    notes: tuple[str, ...]
    left_out: tuple[leftout.Area, ...]


def _start_up(data: bytes, img: FirmwareImage) -> bytes:
    """The start-up code in front of the application, closed areas blanked."""
    first, end = img.prefix, img.prefix + containers.PREFIX_LENGTH
    closed = [leftout.Area(leftout.APPLICATION, max(a.start - first, 0), min(a.end, end) - first, a.what, a.grade)
              for a in leftout.boot(data, img.prefix, img.source_sha256) if a.end > first and a.start < end]
    return leftout.blank(data[first:end], closed)


def find(path: str | Path, member: str | None = None, base: int | None = None) -> Found:
    """Search a firmware file. `base` replaces the load address that the file states."""
    native = codescan.native()
    if not hasattr(native, "code_interrupts"):
        raise UnsupportedError(f"`mstarfw code interrupts` needs a newer mstar_native. With Rust installed, build it in the repository folder: {codescan.BUILD}")
    data = identify.read_firmware(path, member)
    img = FirmwareImage.view_of(data)
    used = codescan.header_base(img) if base is None else base
    if not containers.PREFIX_LENGTH <= used <= 0xFFFFFFFF - len(img.app.content):
        raise UnsupportedError(f"{used:#x} is not a load address for this application")
    areas = leftout.application(data, len(img.app.content), img.source_sha256)
    start_up = _start_up(data, img)
    rows, notes = native.code_interrupts(leftout.blank(img.app.content, areas), used, [(a.start, a.end) for a in areas],
                                         start_up, used - containers.PREFIX_LENGTH)
    if not any(start_up[ENTRY:ENTRY + 0x400]):
        notes = [ENTRIES_CLOSED, *(n for n in notes if not n.startswith("no exception entry"))]
    return Found(tuple(Candidate(r["address"], r["role"], r["likely"], r["tick_word"], tuple(r["evidence"])) for r in rows), tuple(notes), tuple(areas))
