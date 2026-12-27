"""fwtool.refit: an application patch keeps the stock stream outside a few windows, and falls back to
recompressing the whole stream when it cannot. No hardware."""

import random
import zlib

import pytest

from fwtool import builder, layout, refit

SECTOR = layout.SECTOR
START = 3 * SECTOR + 0x880


def _data(n: int) -> bytes:
    rng = random.Random(7)
    words = [bytes(rng.randrange(256) for _ in range(rng.randrange(3, 9))) for _ in range(400)]
    return b"".join(rng.choice(words) for _ in range(n))[: n * 4]


def _flash(data: bytes) -> tuple[bytes, int]:
    packer = zlib.compressobj(6, zlib.DEFLATED, -15)
    stream = packer.compress(data) + packer.flush()
    return bytes(START) + stream + bytes(SECTOR), len(stream)


def test_the_fitted_stream_keeps_its_length_and_changes_few_sectors():
    old = _data(40_000)
    base, length = _flash(old)
    new = bytearray(old)
    new[1000:1004] = b"\x11\x22\x33\x44"
    packed = refit.fit(base, START, length, bytes(new))
    assert packed is not None and len(packed) == length
    assert zlib.decompressobj(-15).decompress(packed) == bytes(new)
    stock = base[START : START + length]
    changed = {(START + i) // SECTOR for i in range(length) if packed[i] != stock[i]}
    assert changed and len(changed) < length // SECTOR // 2
    assert max(changed) < (START + length) // SECTOR  # the shared last sector stays


def test_a_stream_inside_one_sector_is_not_fitted():
    old = bytes(range(256)) * 4
    base, length = _flash(old)
    assert refit.fit(base, START, length, b"x" + old[1:]) is None


def test_a_change_in_the_shared_last_sector_is_not_fitted():
    old = _data(40_000)
    base, length = _flash(old)
    assert refit.fit(base, START, length, old[:-4] + b"abcd") is None


@pytest.mark.parametrize("problem,text", [([], None), ([8], "not zero")])
def test_the_spare_bytes_must_be_free(problem, text):
    base = bytearray(64)
    for at in problem:
        base[at] = 1
    found = builder._spare_problem(bytes(base), 0, 8, ())
    assert found is None if text is None else text in found
