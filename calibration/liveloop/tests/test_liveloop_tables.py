"""The 3D tables that belong to the calibration data (the firmware's keep.c built for this machine): the packing, the
format, by message and from the made-up flash. Nothing is opened or sent."""

import struct
import zlib

import pytest
from liveloop import cube, fake
from liveloop.link import Stop, format2
from liveloop_support import link_to

STOCK = fake.made_up_identity()
UNIT = zlib.crc32(b"\xff" * 0xF8A)


def table(share: float) -> bytes:
    return cube.to_bytes(cube.build(lambda rgb: [share * v for v in rgb], STOCK, "ycbcr2020"))


REFERENCE, ZONED = table(0.95), table(0.9)


def monitor(lib, **options):
    return fake.Monitor(lib, "reference", **options).arm()


def pack(words: bytes) -> bytes:
    return format2.pack_table(words, STOCK)


def test_the_packed_table_keeps_identity_exact_and_every_word_within_8():
    for words in (cube.to_bytes(STOCK), REFERENCE):
        packed = pack(words)
        assert len(packed) == format2.TABLE_BYTES == 22248
        raw = []
        for i in range(0, len(packed), 3):
            a, b, c = packed[i : i + 3]
            raw += [a | (b & 15) << 8, b >> 4 | c << 4]
        back = [s + 16 * ((r ^ 0x800) - 0x800) for r, s in zip(raw, (w for p in STOCK for w in p), strict=True)]
        off = [abs(x - y) for x, y in zip(back, struct.unpack(f"<{len(back)}H", words), strict=True)]
        assert max(off) == 0 if words == cube.to_bytes(STOCK) else max(off) <= 8


def test_the_brightest_words_do_not_round_past_16_bits(lib):
    """65,528 and up would round to 65,536, which the monitor's 16-bit words take as 0."""
    points = [[0xFFFF if 0xFFFF - w <= 0x3200 else w for w in point] for point in STOCK]
    top = cube.to_bytes(points)
    packed = pack(top)
    raw = [v for a, b, c in zip(*[iter(packed)] * 3, strict=True) for v in (a | (b & 15) << 8, b >> 4 | c << 4)]
    back = [s + 16 * ((r ^ 0x800) - 0x800) for r, s in zip(raw, (w for p in STOCK for w in p), strict=True)]
    assert 0xFFF0 <= max(back) <= 0xFFFF and min(back) >= 0
    link = link_to(monitor(lib))
    cube.Cube(link).send(points, STOCK)
    link.send(format2.with_tables(format2.block({}), {"reference": packed}))  # the monitor packs the same bytes
    assert cube.Cube(link).stored().crc == zlib.crc32(packed)


def test_the_format_names_tables_and_places_them():
    tables = {"reference": pack(REFERENCE), "zoned": pack(ZONED)}
    block = format2.with_tables(format2.block({}), tables, UNIT)
    assert struct.unpack_from("<I", block, 28)[0] == 3
    image = format2.image(block, tables)
    assert len(image) == 0x10000 and image[0x4000 : 0x4000 + 22248] == tables["reference"]
    assert image[0x9800 : 0x9800 + 22248] == tables["zoned"] and 0x9800 + 22248 < 0x10000
    assert format2.with_tables(block, {}) == format2.block({})
    with pytest.raises(ValueError, match="Pleasing"):
        format2.with_tables(format2.block({}), {"pleasing": pack(REFERENCE)})
    with pytest.raises(ValueError, match="not the table"):
        format2.image(block, {"reference": pack(ZONED), "zoned": pack(ZONED)})


def test_each_mode_gets_its_own_table_by_message(lib):
    mon = monitor(lib)
    link = link_to(mon)
    tables = cube.Cube(link)
    block = format2.with_tables(format2.block({}), {"reference": pack(REFERENCE), "zoned": pack(ZONED)})
    with pytest.raises(Stop, match="refused"):
        link.send(block)  # neither table was sent
    assert tables.stored().named == ()
    tables.send(cube.from_bytes(REFERENCE), STOCK)
    tables.keep("reference")
    with pytest.raises(Stop, match="refused"):
        link.send(block)  # the second is missing: nothing changes
    link.current = None
    assert tables.stored().named == ()
    tables.send(cube.from_bytes(ZONED), STOCK)
    link.send(block)
    now = tables.stored()
    assert (now.state, now.held, now.named) == ("held", ("reference", "zoned"), ("reference", "zoned"))
    assert now.crc == zlib.crc32(pack(REFERENCE))
    mon.number("t_mode").value = 3
    assert tables.stored().crc == zlib.crc32(pack(ZONED))
    link.drop()
    assert tables.stored().named == ()


def test_a_copy_in_flash_comes_whole_or_without_its_tables(lib):
    tables = {"zoned": pack(ZONED)}
    whole = format2.image(format2.with_tables(format2.block({}), tables, UNIT), tables)
    damaged = whole[:0x9800] + bytes([whole[0x9800] ^ 1]) + whole[0x9801:]
    other = format2.image(format2.with_tables(format2.block({}), tables, UNIT + 1), tables)
    for image, state, why in ((whole, "held", "ok"), (damaged, "refused", "damaged or half written (zoned)"),
                              (other, "refused", "for another monitor")):
        now = cube.Cube(link_to(monitor(lib, flash=(image, b"")))).stored()
        assert now.state.startswith(state) and now.why[0] == why, now
