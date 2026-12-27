"""What the flasher needs from a flash chip."""

from typing import Protocol


class FlashError(Exception):
    """A flash operation did not do what was asked."""


# The id bytes of a chip that does not drive the line: busy, absent, or the scaler is not in ISP.
SILENT_IDS = (b"\x00\x00\x00", b"\xff\xff\xff")


def id_problem(identity: bytes) -> str:
    """What to say about a flash id that is not the expected one."""
    if identity in SILENT_IDS:
        return f"the flash chip is busy or not answering (flash id reads {identity.hex()})"
    return f"unexpected flash id {identity.hex()}"


class Grant:
    """The one exception to the refused sectors, set only by emergency.py: these sectors, and only the
    bytes this session's backup holds there. While it is set, nothing else may be erased or programmed."""

    # A lost 02 of a one-byte program turns the top address byte into the opcode: here a 4 KB or 32 KB
    # erase at an unrelated address. The repair sends these as one longer frame, which then does nothing.
    ERASE_OPCODE_BANKS = (0x20, 0x52)

    def __init__(self, backup: bytes, sectors: frozenset[int]) -> None:
        self.backup, self.sectors = bytes(backup), sectors

    def check_erase(self, sector: int) -> None:
        if sector not in self.sectors:
            raise FlashError(f"refusing to erase {sector:#x}: not a sector under repair")

    def check_program(self, address: int, data: bytes) -> None:
        if (address - address % 4096 not in self.sectors
                or bytes(data) != self.backup[address : address + len(data)]):
            raise FlashError(f"refusing to program {address:#x}: not the backup's bytes of a sector under repair")


class Flash(Protocol):
    grant: Grant | None
    def identify(self) -> bytes: ...

    def status(self) -> int: ...

    def read(self, address: int, length: int) -> bytes: ...

    def read_after(self, filler: bytes, length: int) -> bytes:
        """Read `length` bytes at address len(filler), sending `filler` in the command."""

    def prepare_write(self) -> None:
        """Put the monitor in the state in which writing is done, and enter ISP. Called once,
        before the first flash command of a writing session."""

    def recover(self) -> None:
        """Close any half-sent transaction, drop write enable, wait for the chip to be idle."""

    def erase_sector(self, address: int) -> None: ...

    def program_page(self, address: int, data: bytes) -> None: ...

    def reset(self) -> None:
        """Leave ISP and restart the monitor. Only after everything has been verified."""
