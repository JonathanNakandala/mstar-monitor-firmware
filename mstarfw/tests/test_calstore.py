"""image/calstore.py and the calibration copies of a layout policy, on blocks made up here: no image of a monitor."""

import copy
import json
import struct
import zlib

import pytest

from mstarfw.image import calstore, flashplan

FAMILY = "dell-up2718q"
A, B, SIZE = 0xA30000, 0xA40000, 0x1000000
TABLE = [bytes([n]) * calstore.TABLE_BYTES for n in (1, 2)]


def sealed(block: bytearray) -> bytes:
    block[12:16] = zlib.crc32(block[16 : calstore.LENGTH]).to_bytes(4, "little")
    return bytes(block)


def block(mask=3, **words) -> bytes:
    out = bytearray(calstore.LENGTH)
    struct.pack_into("<4sHH I", out, 0, b"HDR2", 2, 64, calstore.LENGTH)
    struct.pack_into("<I", out, 16, 1)
    struct.pack_into("<I", out, 28, mask)
    for i, table in enumerate(TABLE):
        struct.pack_into("<I", out, 40 + 4 * i, zlib.crc32(table) if mask >> i & 1 else 0)
    struct.pack_into("<II", out, 48, calstore.APP_ID if mask else 0, 7 if mask else 0)
    for at, value in words.items():
        out[int(at[1:])] = value
    return sealed(out)


def stored(mask=3, **words) -> bytes:
    out = bytearray(b"\xff" * calstore.COPY)
    out[: calstore.LENGTH] = block(mask, **words)
    for i, at in enumerate(calstore.TABLES):
        if mask >> i & 1:
            out[at : at + calstore.TABLE_BYTES] = TABLE[i]
    return bytes(out)


def test_a_whole_calibration_passes_with_unused_sectors_erased_or_zero():
    for mask in range(4):
        good = stored(mask)
        assert calstore.problem(good) is None
        assert calstore.problem(good[:0x2000] + bytes(0x2000) + good[0x4000:]) is None
    assert calstore.problem(stored(1)[:0xF000] + bytes(0x1000)) is None


@pytest.mark.parametrize("at", [0, 4, 6, 8, 12, 16, 300, 3695, 3696, 0x2000, 0x3FFF, 0x4000, 0x4000 + 22247, 0x97FF, 0x9800, 0xEFFF, 0xF000])
def test_one_changed_byte_is_refused(at):
    bad = bytearray(stored())
    bad[at] ^= 1
    assert calstore.problem(bytes(bad))


def test_what_nothing_reads_is_refused_even_with_a_right_crc():
    for words in ({"_20": 1}, {"_20": 5}, {"_21": 2}, {"_22": 1}, {"_24": 1}, {"_28": 7}, {"_38": 1}, {"_48": 0}, {"_56": 1}, {"_63": 1}):
        assert calstore.problem(stored(**words)), words
    assert calstore.problem(stored(0, _52=1)) and calstore.problem(stored(0, _40=1))
    assert calstore.problem(stored()[:-1]) and calstore.problem(bytes(calstore.COPY)) and calstore.problem(b"\xff" * calstore.COPY)


def test_a_change_writes_the_block_or_erases():
    erased = b"\xff" * calstore.COPY
    assert calstore.change_problem(stored(), [0, 0x4000]) is None and calstore.change_problem(erased, [0]) is None
    assert calstore.change_problem(stored(), [0x4000]) and calstore.change_problem(bytes(calstore.COPY), [0])


def test_the_plan_takes_it_alone_and_writes_the_block_last():
    view, base = flashplan.policy_view(FAMILY), bytes(SIZE)
    if not view.calibrations:
        pytest.skip("the policy names no calibration copies")

    def plan(*spans):
        target = bytearray(base)
        for at, data in spans:
            target[at : at + len(data)] = data
        return flashplan.usb_plan(base, bytes(target), view)

    for at in (A, B):
        good = plan((at, stored()))
        assert good["verdict"] == flashplan.V_PARTITION and good["calibration"] and good["write_order"][-1] == at
    for spans in (((A, stored()), (B, stored())), ((A, stored()), (A - 1, b"\1")), ((A, stored()), (0x300000, b"\1")),
                  ((A, stored()[:-1] + b"\1"),), ((A + 0x4000, TABLE[0]),), ((A, b"\1" * 0x1000),), ((0xA50000, stored()),)):
        bad = plan(*spans)
        assert bad["verdict"] == flashplan.V_PROGRAMMER and not bad["calibration"] and A not in bad["write_order"]


def test_a_policy_cannot_lay_a_calibration_over_another_place():
    policy = json.loads(json.dumps(flashplan.load_policy(FAMILY)))
    for start, end in (("0xA20000", "0xA30000"), ("0xFF0000", "0x1000000"), ("0x350000", "0x360000"), ("0xA38000", "0xA48000")):
        bad = copy.deepcopy(policy)
        bad["calibration-copies"] = [{"start": start, "end": end, "label": "x", "reason": "y"}]
        with pytest.raises(ValueError):
            flashplan.parse_policy(bad)
    twice = copy.deepcopy(policy)
    twice["calibration-copies"] = [{"start": "0xA30000", "end": "0xA40000", "label": "x", "reason": "y"}] * 2
    with pytest.raises(ValueError):
        flashplan.parse_policy(twice)
