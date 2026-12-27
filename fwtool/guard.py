"""Early detection of a stray erase or program: read the places where one wrong byte on the way to the
chip could have put it, and stop at the first place that no longer holds what it must. After an erase at
once; for page programs the places are noted page by page and all read after the sector's last page (up
to 15 further pages after a stray), before the read-back and before any other sector is touched.

Watched: everything below layout.FREE_AREA (boot code, PM banks, descriptor, application, partition 0109,
data partitions, trailer). Damage there can stop the monitor from starting; above it nothing is needed for
a start, and the final whole-chip compare still finds it.

Places read for a command meant for address `a2 a1 a0`:
  any       another top byte a2: the same 64 KB offset in every watched block
  erase     another a1, or the opcode turned into 52 / D8: the whole 64 KB block of the target
  program   (read once per sector, after its last page) lost a2: page 0 of block a1; lost a1: page 0 of the target's block; repeated a2: page a2 of
            that block; repeated 02: page 02 a2 a1; a2 = 20 or 52 and lost 02: an erase in block a1
            (a lost or repeated a0, or a repeated a1, stays in the page being written: its read-back)
  sector    another a1 in a program: the target's 64 KB block, once after the sector's last page
  failure   after any failed sector attempt: every watched sector (two wrong bytes end here too)
Not seen here (the final whole-chip compare is the next chance): two or more wrong bytes in one address
of a command whose own sector still reads back right (it was already blank, or already held the data),
damage above FREE_AREA, a status register change.
"""

from collections.abc import Callable, Iterable

from . import layout

END = layout.FREE_AREA
BLOCK = 0x10000


class Stray(Exception):
    """A watched sector changed although nothing was meant to change it. Write nothing more."""

    def __init__(self, sector: int) -> None:
        Exception.__init__(self, f"stray write: sector {sector:#x} changed although it was not being written")
        self.sector = sector


def same(sector: int, actual: bytes, wanted: bytes) -> bool:
    """Does `actual`, read at `sector`, hold `wanted`? Cleared bits in the unused PM padding count as
    the same: they need no repair (flasher.forgive_padding)."""
    if actual == wanted:
        return True
    return (layout.PADDING_START <= sector and sector + layout.SECTOR <= layout.PADDING_END
            and all(a & w == a for a, w in zip(actual, wanted)))


UNEXPLAINED = 2048  # bytes; one stray command leaves at most a page of them


def unexplained(actual: bytes, wanted: bytes) -> int:
    """How many bytes of `actual` neither an erase, nor a program over `wanted`, nor a cut write of `wanted` can have
    left there: those only set all bits, clear bits, or have not cleared all of them yet."""
    return sum(a != w and a & w != a and a | w != a for a, w in zip(actual, wanted))


def other_monitor(read: Callable[[int, int], bytes], backup: bytes) -> str | None:
    """Why the chip is not the one `backup` was read from, judged by the sectors that are never written (start-up
    code and the like), or None. Damage from a stray or cut write is no reason. Another monitor of the same model and
    firmware may differ too little to be told apart."""
    sectors = [s for s in range(0, END, layout.SECTOR) if layout.protected_reason(s)]
    found = 0
    for sector in sectors:
        span = backup[sector : sector + layout.SECTOR]
        if (data := read(sector, layout.SECTOR)) != span:
            found += unexplained(data, span)
    if found <= UNEXPLAINED:
        return None
    return (f"the parts of the flash that this tool never writes hold other content than the backup ({found} bytes). "
            "This backup is from another monitor. Nothing was written")


def _banks(offset: int) -> Iterable[int]:
    return ((bank << 16) | offset for bank in range((END - 1 >> 16) + 1))


def _block(address: int) -> Iterable[int]:
    return range(address - address % BLOCK, address - address % BLOCK + BLOCK, layout.SECTOR)


class Guard:
    """`expected` is what the chip must hold. `skip` holds sectors whose content is not known (a cut
    write, damage waiting for repair): they are not judged until written."""

    def __init__(self, read: Callable[[int, int], bytes], expected: bytes, skip: Iterable[int] = (),
                 alive: Callable[[], None] = lambda: None) -> None:
        """`alive` raises when the chip is not answering: what was read then is no evidence of damage."""
        self.read, self.alive = read, alive
        self.expected = bytearray(expected)
        self.skip = set(skip)
        self.target: int | None = None  # the sector being written
        self.pending: set[tuple[int, int]] = set()  # (address, length) issued but not yet looked at

    def _note(self, address: int, length: int) -> None:
        sector = layout.sector_of(address)
        if address < END and sector != self.target and sector not in self.skip:
            self.pending.add((address, length))

    def erasing(self, sector: int) -> None:
        self.target = sector
        for at in (*_banks(sector % BLOCK), *_block(sector)):
            self._note(at, layout.SECTOR)

    def programming(self, address: int) -> None:
        page = address - address % layout.PAGE
        self.target = layout.sector_of(address)
        bank = address >> 16
        for at in (*_banks(page % BLOCK), layout.landing_page(address), layout.padding_page_of(address),
                   bank << 16, bank << 16 | bank << 8):  # a1 lost; a2 repeated
            self._note(at, layout.PAGE)
        if address >> 16 in (0x20, 0x52):
            for at in _block(layout.landing_page(address)):
                self._note(at, layout.SECTOR)

    def block(self, sector: int) -> None:
        self.target = sector
        for at in _block(sector):
            self._note(at, layout.SECTOR)

    def everything(self, sector: int) -> None:
        """Something went wrong writing `sector`: look at all that is watched."""
        self.target = sector
        self.pending.add((0, END))

    def check(self) -> None:
        """Read every noted place; raise Stray at the first one that is confirmed changed."""
        runs: list[list[int]] = []
        for address, length in sorted(self.pending):
            if runs and address <= runs[-1][1]:
                runs[-1][1] = max(runs[-1][1], address + length)
            else:
                runs.append([address, address + length])
        for start, end in runs:
            data = self.read(start, end - start)
            if data == self.expected[start:end]:
                continue
            for sector in range(layout.sector_of(start), end, layout.SECTOR):
                a, b = max(sector, start), min(sector + layout.SECTOR, end)
                if (sector not in self.skip and sector != self.target
                        and data[a - start : b - start] != self.expected[a:b] and self.changed(sector)):
                    raise Stray(sector)
        self.pending.clear()

    def changed(self, sector: int) -> bool:
        """Two more whole reads of an idle chip must both differ: a bad read must not start a repair."""
        self.alive()
        wanted = self.expected[sector : sector + layout.SECTOR]
        differs = all(not same(sector, self.read(sector, layout.SECTOR), wanted) for _ in range(2))
        if differs:
            self.alive()
        return differs

    def wrote(self, sector: int, data: bytes) -> None:
        self.expected[sector : sector + layout.SECTOR] = data
        self.skip.discard(sector)
        self.target = None
