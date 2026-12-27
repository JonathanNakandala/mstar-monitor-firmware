"""A simulated DDC/I2C bus with the ISP responder behind it, and bus-level fault injection.

The responder is fwtool's simulated flash chip (`fwtool.fake.ChipBridge`). This module only adds
the I2C layer: each bus transaction is `write(chip, sub, payload)` or `read(chip, offset, n)`, and
a fault is applied to ONE transaction, counted from 1 across writes and reads.

Write faults (the byte stream is `sub + payload`; `byte` indexes it):
  nack_before     address NACKed: nothing delivered, OSError
  nack_at         byte `byte` NACKed: the bytes before it were delivered, then OSError (master STOP)
  timeout_before  nothing delivered, TimeoutError
  timeout_after   everything delivered, then TimeoutError (the host cannot tell)
  lost / repeated byte `byte` dropped / sent twice, success reported
  retry           the whole transaction delivered twice (the DCP retry, up to 6 tries firmware)
Read faults (the offset byte is delivered first, as a write; then `n` bytes are read):
  nack_before, timeout_before, timeout_after (reply consumed), retry (offset delivered twice),
  short (one byte fewer), lost / repeated (reply byte `byte` dropped / doubled)
"""

from collections.abc import Iterator
from dataclasses import dataclass

from ..fake import ChipBridge
from ..isp import ISP_CHANNEL

DEBUG = 0x59
WRITE_KINDS = ("nack_before", "nack_at", "timeout_before", "timeout_after", "lost", "repeated", "retry")
READ_KINDS = ("nack_before", "timeout_before", "timeout_after", "retry", "short", "lost", "repeated")


class Nack(OSError):
    """The slave did not acknowledge."""


@dataclass(frozen=True)
class BusFault:
    tx: int  # which transaction, from 1
    kind: str
    byte: int = 0


class DdcResponder:
    """The bus. `chip_factory(image)` builds the ISP responder."""

    def __init__(self, image: bytes, faults=(), chip_factory=ChipBridge, **chip_args) -> None:
        self.chip = chip_factory(image, **chip_args)
        self.faults = {f.tx: f for f in faults}
        self.tx = 0
        self.log: list[tuple] = []  # ("W", chip, stream) / ("R", chip, offset, n)

    @property
    def memory(self) -> bytearray:
        return self.chip.memory

    # -- writes ----------------------------------------------------------------------------

    def write(self, chip: int, sub: int, payload: bytes = b"", *, filler: int = 0) -> None:
        self.tx += 1
        stream = bytes([sub]) + bytes(payload)
        self.log.append(("W", chip, stream))
        if chip not in (ISP_CHANNEL, DEBUG):
            raise Nack(f"no slave at {chip:#04x}")
        fault = self.faults.get(self.tx)
        if fault is None:
            return self._deliver(chip, stream)
        k = fault.byte
        match fault.kind:
            case "nack_before":
                raise Nack("address NACK")
            case "timeout_before":
                raise TimeoutError("bus timeout")
            case "nack_at":
                self._deliver(chip, stream[:k])
                raise Nack(f"NACK at byte {k}")
            case "timeout_after":
                self._deliver(chip, stream)
                raise TimeoutError("bus timeout after delivery")
            case "lost":
                self._deliver(chip, stream[:k] + stream[k + 1 :])
            case "repeated":
                self._deliver(chip, stream[: k + 1] + stream[k:])
            case "retry":
                self._deliver(chip, stream)
                self._deliver(chip, stream)
            case other:
                raise ValueError(other)

    def _deliver(self, chip: int, stream: bytes) -> None:
        if stream:
            self.chip.write(chip, stream)

    # -- reads -----------------------------------------------------------------------------

    def read(self, chip: int, offset: int, length: int) -> bytes:
        self.tx += 1
        self.log.append(("R", chip, offset, length))
        if chip != ISP_CHANNEL:
            raise Nack(f"no readable slave at {chip:#04x}")
        fault = self.faults.get(self.tx)
        kind = fault.kind if fault else None
        if kind == "nack_before":
            raise Nack("address NACK")
        if kind == "timeout_before":
            raise TimeoutError("bus timeout")
        self.chip.write(chip, bytes([offset]))
        if kind == "retry":
            self.chip.write(chip, bytes([offset]))
        raw = self.chip.read(chip, 0x10000)
        if kind == "timeout_after":
            raise TimeoutError("bus timeout after the reply")
        out = raw[:length]
        k = fault.byte if fault else 0
        if kind == "short":
            out = out[:-1]
        elif kind == "lost":
            out = (raw[:k] + raw[k + 1 :])[:length]
        elif kind == "repeated":
            out = (raw[: k + 1] + raw[k:])[:length]
        return out

    def read_register(self, address: bytes) -> int:
        """The debug channel's register read as the HID script does it. Plain I2C form: (not known)."""
        self.tx += 1
        self.log.append(("REG", address))
        return self.chip.registers.get(int.from_bytes(address, "big"), 0)


def single_faults(log: list[tuple]) -> Iterator[BusFault]:
    """Every single fault of every kind at every transaction (and byte position) of a clean run."""
    for number, entry in enumerate(log, 1):
        if entry[0] == "W":
            size = len(entry[2])
            for kind in WRITE_KINDS:
                if kind in ("nack_at", "lost", "repeated"):
                    for k in range(size if kind != "nack_at" else size + 1):
                        yield BusFault(number, kind, k)
                else:
                    yield BusFault(number, kind)
        elif entry[0] == "R":
            for kind in READ_KINDS:
                if kind in ("lost", "repeated"):
                    for k in range(entry[3]):
                        yield BusFault(number, kind, k)
                else:
                    yield BusFault(number, kind)
