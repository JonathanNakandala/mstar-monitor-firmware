"""A whole made-up flash image that passes every check of a backup: test_fwtool's, with a version name in the application
and something where a real chip has the standby program's code. Nothing in it comes from a monitor."""

from fwtool import builder, holes, layout
from fwtool.checksums import crc32_boot
from fwtool.firmware import app_stream, sha256
from fwtool.manifest import PatchSet
from test_fwtool import BASE

VERSION_AT = 4096


def whole(version: bytes = b"M2T102") -> bytes:
    old = app_stream(BASE).data[VERSION_AT : VERSION_AT + len(version)]
    patch = {"target": "app", "offset": VERSION_AT, "expected": old, "replacement": version, "note": "a version name"}
    image = bytearray(builder.build(BASE, PatchSet(name="v", description="v", base_sha256=sha256(BASE), patches=[patch]))[0])
    for start, end in holes.BLANKED[:2]:
        image[start:end] = (b"made-up pm code " * 64)[: end - start]
    image[layout.TRAILER_CRC_AT : layout.TRAILER_CRC_AT + 4] = crc32_boot(bytes(image[: layout.TRAILER_CRC_AT])).to_bytes(4, "big")
    return bytes(image)


WHOLE = whole()
