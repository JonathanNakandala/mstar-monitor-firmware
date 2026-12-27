"""The flash over an HDMI cable from Linux: ddc_isp.DdcFlash with two differences.

1. Reads are up to 4096 bytes. DdcFlash's 16-byte limit is for the Mac's DCP; dump.py
   reads 4096 at a time over this route.
2. Programs follow fwtool.isp.IspFlash.program_page, the policy of the USB route. DdcFlash refuses
   every address below 0x940000, which is where the application is: it could not repair anything.

Every bus error becomes a FlashError, so that fwtool's sector retry handles it.
"""

from __future__ import annotations

from contextlib import contextmanager

from . import recover_reuse  # noqa: F401  (the structlog stand-in; must come first)
from ..flash import FlashError
from ..isp import END
from .ddc_isp import DdcFlash


class LinuxBus:
    """ddc_isp.Bus over `linux_i2c.I2cDev` (or anything with its `transfer`)."""

    def __init__(self, device) -> None:
        self.device = device

    def write(self, chip: int, sub: int, payload: bytes = b"", *, filler: int = 0) -> None:
        self.device.transfer(chip, bytes([sub]) + bytes(payload))

    def read(self, chip: int, offset: int, length: int) -> bytes:
        return self.device.transfer(chip, bytes([offset]), length)


@contextmanager
def _bus_errors(doing: str):
    try:
        yield
    except OSError as error:
        raise FlashError(f"bus error while {doing}: {error.strerror or error}") from error


class RecoveryFlash(DdcFlash):
    def __init__(self, bus, *, chunk: int = 4096, **kw) -> None:
        if not 1 <= chunk <= 4096:
            raise ValueError("chunk must be 1..4096")
        # settle=0: every transfer is a blocking ioctl; dump.py reads with no pause.
        super().__init__(bus, settle=0.0, halt_cores=False, **kw)
        self.chunk = chunk

    @property
    def grant(self):
        """fwtool's permission for a refused sector, seen by the erase (DdcFlash) and the program
        (IspFlash) alike."""
        return self._halter.grant

    @grant.setter
    def grant(self, value) -> None:
        self._halter.grant = value

    def _query(self, command: bytes, length: int) -> bytes:
        try:
            return super()._query(command, length)
        except (OSError, FlashError):
            # DdcFlash leaves chip select low after a failed read: the next command would be
            # appended to this one. End it, as fwtool.isp does.
            try:
                self._send(END)
            except OSError:
                pass
            raise

    def identify(self) -> bytes:
        with _bus_errors("reading the flash id"):
            return super().identify()

    def status(self, command: bytes = b"\x05") -> int:
        with _bus_errors("reading the status register"):
            return super().status(command)

    def security_register(self) -> int:
        with _bus_errors("reading the security register"):
            return self._query(b"\x2b", 1)[0]

    def read(self, address: int, length: int) -> bytes:
        out = bytearray()
        with _bus_errors(f"reading {address:#08x}"):
            while len(out) < length:
                n = min(self.chunk, length - len(out))
                out += self._query(b"\x03" + (address + len(out)).to_bytes(3, "big"), n)
        return bytes(out)

    def read_after(self, filler: bytes, length: int) -> bytes:
        with _bus_errors("checking the link"):
            return super().read_after(filler, length)

    def prepare_write(self) -> None:
        with _bus_errors("entering ISP"):
            super().prepare_write()

    def recover(self) -> None:
        with _bus_errors("closing the last command"):
            super().recover()

    def erase_sector(self, address: int) -> None:
        with _bus_errors(f"erasing {address:#08x}"):
            super().erase_sector(address)

    def program_page(self, address: int, data: bytes) -> None:
        with _bus_errors(f"programming {address:#08x}"):
            self._halter.program_page(address, data)  # IspFlash: protections and frame sizes
