"""The free-flash module: header, packer and checks. The loader's own code reads the same layout.

Flash layout at layout.MODULE_AREA, all fields little-endian:
  +0x00 magic "AEMD"      +0x04 CRC-32 (zlib) of [+0x08, end of body)
  +0x08 app build id      +0x0c load address of the body in RAM
  +0x10 body length       +0x14 entry offset into the body
  +0x18 8 reserved bytes  +0x20 body
"""

import struct
import zlib

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import layout

MAGIC = b"AEMD"
HEADER = 32
STATE = 0x5324F0  # first free heap byte in stock; the reservation starts here
STOCK_BREAK = STATE
NEW_BREAK = 0x5424F0
LOAD = STATE + 0x30
MAX_BODY = layout.SECTOR - HEADER  # one flash sector; the reservation in RAM is larger
# Part of the module interface: a module that patches application code calls this afterwards
# (no arguments, returns with jr r9, clobbers r3-r7).
ICACHE_INVALIDATE = 0x2003C4


class ModuleError(Exception):
    pass


class ModuleHeader(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    build_id: int = Field(ge=0, le=0xFFFFFFFF)
    load: int = Field(default=LOAD, ge=0, le=0xFFFFFFFF)
    length: int = Field(ge=1, le=MAX_BODY)
    entry: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def entry_inside(self) -> "ModuleHeader":
        if self.entry >= self.length:
            raise ValueError("entry is outside the body")
        return self


def build_id(app: bytes) -> int:
    """Identifies the application a module's addresses belong to."""
    return zlib.crc32(app)


def pack(body: bytes, app_build_id: int, entry: int = 0) -> bytes:
    header = ModuleHeader(build_id=app_build_id, length=len(body), entry=entry)
    rest = struct.pack("<IIII8x", header.build_id, header.load, header.length, header.entry) + body
    return MAGIC + struct.pack("<I", zlib.crc32(rest)) + rest


def unpack(data: bytes, app_build_id: int) -> tuple[ModuleHeader, bytes]:
    """The checks the loader makes, in the same order. Raises ModuleError where it would skip."""
    if len(data) < HEADER or data[:4] != MAGIC:
        raise ModuleError("no module header")
    crc, found_id, load, length, entry = struct.unpack_from("<IIIII", data, 4)
    if found_id != app_build_id:
        raise ModuleError("built for another application")
    if load != LOAD:
        raise ModuleError("wrong load address")
    if not 1 <= length <= MAX_BODY:
        raise ModuleError("bad length")
    if entry >= length:
        raise ModuleError("entry outside the body")
    if zlib.crc32(data[8 : HEADER + length]) != crc:
        raise ModuleError("CRC mismatch")
    header = ModuleHeader(build_id=found_id, load=load, length=length, entry=entry)
    return header, data[HEADER : HEADER + length]


def install(image: bytes, packed: bytes | None, area: int = layout.MODULE_AREA) -> bytes:
    """`image` with the module at `area` (one of layout.MODULE_AREAS) replaced. None erases the header sector
    (disarm). The slot covers layout.MODULE_AREA only; it ends below layout.SIM_MODULE_AREA."""
    if area not in layout.MODULE_AREAS:
        raise ModuleError(f"{area:#x} is not a module area")
    at = layout.SLOT_MAGIC_AT
    if area == layout.MODULE_AREA and image[at : at + 4] == layout.SECOND_MAGIC.to_bytes(4, "little"):
        raise ModuleError("the image holds a second slot, which covers the module sector")
    if packed is not None and len(packed) > layout.SECTOR:
        raise ModuleError("the module does not fit in one sector")
    out = bytearray(image)
    out[area : area + layout.SECTOR] = (
        (packed or b"").ljust(layout.SECTOR, b"\xff"))
    return bytes(out)
