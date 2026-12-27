"""The feature slot: format, packer and checks, and the manager's constants.

The one source of these numbers, for the packer here and for the manager's own code.

Slot header, little-endian, 32 bytes, body follows:
  +0x00 magic "AESL"      +0x04 CRC-32 (zlib) of [+0x08, end of body)
  +0x08 app build id      +0x0c load address of the body (FEATURE)
  +0x10 body length       +0x14 entry offset into the body
  +0x18 sequence number   +0x1c u8 home block (slot address >> 16)
  +0x1d u8 manager interface the code needs: 0 for the older loader's manager, 1 for manager-ab
  +0x1e u16 RAM the feature needs from FEATURE up, body included, in 16-byte units
"""

import struct
import zlib

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import layout, module

MAGIC = b"AESL"
HEADER = 32
SLOTS = (0xA10000, 0xA20000)
MANAGER_IF = 1  # manager-ab's interface; code that needs a newer one is refused
# manager-ab's record of the copy it set aside: in the EEPROM, this far after the loader's attempt record
BAN_EE_OFFSET = 0x10
BAN_MAGIC = b"LB"
SLOT_SIZE = 0x10000
FEATURE = 0x534000  # fixed run address of a feature module's body
RESERVATION_END = module.NEW_BREAK  # the loader's 64 KB heap reservation
FEATURE_MAX = RESERVATION_END - FEATURE  # 58,608 bytes
RAM_UNIT = 16  # FEATURE_MAX is a whole number of these
CHUNK = 1024  # bytes of body read per main-loop pass
AUTOLOAD_DELAY = 30_000  # ticks after the manager's first call, autoload builds only

# DDC: Set VCP EA = 0xFExx. Stock ignores values other than FE00/FE01; FE02/03, FE10/11 and
# FE20+n are taken by the stage modules.
CMD_SKIP = 0x40
CMD_LOAD = 0x41
# Features take their arm commands from FE80..FEFF only. Reserved below that, never to be reused
# by a feature: 00/01 stock, 02/03 hdrtest, 10/11 probe, 20..2F sprreport stage, 40/41 manager,
# 60..6F trapcheck. build_features.py checks every feature's commands against these.
FEATURE_CMD_FIRST = 0x80
FEATURE_CMD_LAST = 0xFF
RESERVED_CMDS = frozenset({0x00, 0x01, 0x02, 0x03, 0x10, 0x11, CMD_SKIP, CMD_LOAD,
                           *range(0x20, 0x30), *range(0x60, 0x70)})

IDLE, CHOOSE, LOADING, ACTIVE, FAILED, SKIPPED = range(6)
PHASES = ("idle", "choose", "loading", "active", "failed", "skipped")
OK, E_MAGIC, E_APP, E_LOAD, E_LENGTH, E_ENTRY, E_HOME, E_RAM, E_READ, E_CRC = range(10)
E_VERSION, E_BANNED = 10, 11  # manager-ab only
ERRORS = ("ok", "magic", "application", "load address", "length", "entry", "home block",
          "RAM size", "read failed", "CRC", "interface version", "set aside")
REPORT_KIND = 0x70  # | phase, in the F1 9B bytes (report.s)


class SlotError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(ERRORS[code])
        self.code = code


class SlotHeader(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    crc: int = Field(ge=0, le=0xFFFFFFFF)
    build_id: int = Field(ge=0, le=0xFFFFFFFF)
    load: int = Field(default=FEATURE, ge=0, le=0xFFFFFFFF)
    length: int = Field(ge=1, le=FEATURE_MAX)
    entry: int = Field(ge=0)
    sequence: int = Field(ge=0, le=0xFFFFFFFF)
    home: int = Field(ge=0, le=0xFFFF)
    ram_units: int = Field(ge=1, le=FEATURE_MAX // RAM_UNIT)

    @model_validator(mode="after")
    def consistent(self) -> "SlotHeader":
        if self.entry >= self.length:
            raise ValueError("entry is outside the body")
        if self.length > self.ram_units * RAM_UNIT:
            raise ValueError("the body does not fit the declared RAM")
        return self


def parse_header(header: bytes, app_id: int, slot: int) -> SlotHeader:
    """The manager's header checks, in its order. Raises SlotError."""
    if header[:4] != MAGIC:
        raise SlotError(E_MAGIC)
    crc, found_app, load, length, entry, sequence, home, ram = struct.unpack_from(
        "<IIIIIIHH", header, 4)
    if found_app != app_id:
        raise SlotError(E_APP)
    if load != FEATURE:
        raise SlotError(E_LOAD)
    if not 1 <= length <= FEATURE_MAX:
        raise SlotError(E_LENGTH)
    if entry >= length:
        raise SlotError(E_ENTRY)
    if home != slot >> 16:
        raise SlotError(E_HOME)
    if ram > FEATURE_MAX // RAM_UNIT or length > ram * RAM_UNIT:
        raise SlotError(E_RAM)
    return SlotHeader(crc=crc, build_id=found_app, load=load, length=length, entry=entry,
                      sequence=sequence, home=home, ram_units=ram)


def pack(body: bytes, app_id: int, slot: int, sequence: int, *, entry: int = 0,
         ram: int | None = None, interface: int = 0) -> bytes:
    """Header and body as they sit at flash `slot`. `ram` is the bytes needed from FEATURE up."""
    if slot not in SLOTS:
        raise ValueError(f"{slot:#x} is not a feature slot")
    units = -(-max(ram or 0, len(body)) // RAM_UNIT)
    SlotHeader(crc=0, build_id=app_id, length=len(body), entry=entry, sequence=sequence,
               home=slot >> 16, ram_units=units)  # refuses an overrun of the reservation
    rest = struct.pack("<IIIIIBBH", app_id, FEATURE, len(body), entry, sequence, slot >> 16,
                       interface, units) + body
    return MAGIC + struct.pack("<I", zlib.crc32(rest)) + rest


def install(image: bytes, slot: int, packed: bytes | None) -> bytes:
    """An offline image with `slot`'s 64 KB block replaced (None: erased). Nothing is flashed."""
    if slot not in SLOTS or len(image) != layout.FLASH_SIZE:
        raise ValueError("not a slot, or not a full chip image")
    if packed is not None and len(packed) > SLOT_SIZE:
        raise ValueError("does not fit the slot")
    out = bytearray(image)
    out[slot : slot + SLOT_SIZE] = (packed or b"").ljust(SLOT_SIZE, b"\xff")
    return bytes(out)
