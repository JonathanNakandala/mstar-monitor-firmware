"""A fake chip that receives a wrong address or opcode at chosen erase and program commands, and what
the repair tests share. Synthetic images and fake chips only."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from fwtool import flasher, guard, layout
from fwtool.builder import changed_sectors
from fwtool.fake import FakeBridge
from test_fwtool import APPLICATION, BASE


def top(bank):
    """The a2 byte replaced."""
    return lambda c: c[:1] + bytes([bank]) + c[2:]


def middle(a1):
    return lambda c: c[:2] + bytes([a1]) + c[3:]


def to(address):
    return lambda c: c[:1] + address.to_bytes(3, "big") + c[4:]


def opcode(op):
    return lambda c: bytes([op]) + c[1:] if c[0] == 0x20 else c


def lost_a2(c):
    return c[:1] + c[2:]


class Wrong:
    """Mixin for FakeBridge: `wrong[n]` changes the n-th erase or program command the chip receives."""

    def __init__(self, image, wrong=None, **kw):
        super().__init__(image, **kw)
        self.wrong = dict(wrong or {})
        self.always = None
        self.sent = 0
        self.ops: list[int] = []  # the address each command acted on
        self.codes: list[int] = []
        self.hit: dict[int, list[int]] = {}  # command number -> watched sectors it changed

    def _execute(self, command):
        if command[:1] not in (b"\x20", b"\x02") or not (self.wel and self.in_isp):
            return super()._execute(command)
        self.sent += 1
        change = self.wrong.get(self.sent) or self.always
        if change:
            command = change(command)
            before = bytes(self.memory[: guard.END])
        self.ops.append(int.from_bytes(command[1:4], "big"))
        self.codes.append(command[0])
        super()._execute(command)
        if change:
            intended = self.sector
            self.hit[self.sent] = [s for s in changed_sectors(before.ljust(layout.FLASH_SIZE, b"\0"),
                                   bytes(self.memory[: guard.END]).ljust(layout.FLASH_SIZE, b"\0"))
                                   if s != intended]

    def _isp(self, data):
        if data[:1] == b"\x10" and data[1:2] in (b"\x20", b"\x02") and len(data) >= 5:
            self.sector = layout.sector_of(int.from_bytes(data[2:5], "big"))
        super()._isp(data)


class Bridge(Wrong, FakeBridge):
    pass


def engine(bridge, **config):
    from fwtool.isp import IspFlash

    config.setdefault("link_frames", 8)
    return flasher.Flasher(IspFlash(bridge, sleep=lambda _s: None), flasher.Config(**config))


def apply(bridge, session, **config):
    return engine(bridge, **config).apply(APPLICATION, BASE, session, allow_boot_critical=True)


def watched_differs(memory, image) -> list[int]:
    """Watched sectors that do not hold `image` (cleared bits in the unused PM padding aside)."""
    return [s for s in range(0, guard.END, layout.SECTOR)
            if not guard.same(s, memory[s : s + layout.SECTOR], image[s : s + layout.SECTOR])]
