"""Readings that count: the log, one reading of the meter, and the watch on whether the monitor still holds the data."""

import json
import time
from pathlib import Path

import numpy as np

from . import patches as sets
from .link import SOURCES, SWITCHES, Link, Stop, format2

ABORT_NITS = 1600  # far above the panel's specification
CHECK_EVERY = 8  # patches between two status questions


class TimeUp(Stop):
    """The time limit of the run."""


class Log:
    """Every reading and every decision, one JSON object a line, on disk before the next step."""

    def __init__(self, path: Path):
        self.folder = path.parent
        self.file = path.open("x")

    def write(self, kind: str, **fields) -> None:
        self.file.write(json.dumps({"time": time.time(), "kind": kind, **fields}) + "\n")
        self.file.flush()

    def close(self) -> None:
        self.file.close()


def take(meter, log: Log, patch: sets.Patch, **where) -> tuple[float, float, float]:
    """One reading, logged; read again once after a meter error."""
    for attempt in (1, 2):
        try:
            xyz = tuple(float(v) for v in meter(patch))
            if not (np.isfinite(xyz).all() and min(xyz) >= 0):
                raise RuntimeError(f"not a reading: {xyz}")
            break
        except (RuntimeError, OSError, TimeoutError) as e:
            log.write("meter error", **where, label=patch.label, error=str(e), attempt=attempt)
    else:
        raise Stop(f"the meter failed twice at {patch.label}")
    log.write("reading", **where, label=patch.label, code=patch.code, wire=patch.wire, window=patch.window, XYZ=xyz)
    if xyz[1] > ABORT_NITS:
        raise Stop(f"{patch.label} reads {xyz[1]:.0f} cd/m2, far above the specification")
    return xyz


class Guard:
    """Readings of a monitor that holds the data: `check` asks, and what was read since the last good answer is taken
    back if the answer is not good."""

    def __init__(self, link: Link, meter, log: Log):
        self.link, self.meter, self.log = link, meter, log
        self.block, self.mask, self.strength, self.mode = b"", 0, 40, "reference"
        self.count, self.unchecked, self.deadline, self.clock = 0, [], None, time.monotonic

    def data_switches(self) -> int:
        """Bits of the switches the data itself asks for (a format with switches)."""
        of = getattr(format2, "switches_of", None)
        return sum(SWITCHES[n] for n in of(self.block, self.mode)[0]) if of else 0

    def in_force(self) -> bool:
        status = self.link.status()
        return (status.applied and status.source == SOURCES[3] and status.crc == format2.crc_of(self.block)
                and status.uniform == (self.mode == "reference") and status.switches == self.mask | self.data_switches())

    def check(self) -> None:
        try:
            good = self.in_force()
            error = None if good else "the data is gone, or the mode, the switches or the backlight changed"
        except Stop as e:
            error = str(e)
        if error:
            self.log.write("invalid", readings=self.unchecked, error=error)
            raise Stop(f"{error}; the last {len(self.unchecked)} readings do not count")
        self.unchecked = []

    def read(self, patch: sets.Patch, **where) -> tuple[float, float, float]:
        if self.deadline is not None and self.clock() > self.deadline:
            raise TimeUp("the time limit of this run")
        self.count += 1
        self.unchecked.append(self.count)
        xyz = take(self.meter, self.log, patch, n=self.count, **where)
        wanted = patch.wanted[1]
        dark = wanted > 2 and xyz[1] < 0.25 * wanted  # black where light should be
        if len(self.unchecked) >= CHECK_EVERY or dark:
            self.check()
        return xyz
