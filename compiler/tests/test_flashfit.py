"""flashfit: a patched stream keeps the stock stream's length and changes only a few sectors, and inflates to the patched data.

Synthetic data for the encoder; the Dell dump (read up to the application tail only) for the real stream, when present. No emulator."""
import random
import zlib

import pytest

import flashfit


def sample(seed: int = 3, size: int = 300_000) -> bytes:
    r = random.Random(seed)
    words = [bytes(r.randbytes(r.randrange(2, 9))) for _ in range(3000)]
    out = bytearray()
    while len(out) < size:
        out += r.choice(words) if r.random() < 0.97 else bytes(r.randrange(20, 600))
    return bytes(out[:size])


def deflate(data: bytes) -> bytes:
    c = zlib.compressobj(6, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()


@pytest.mark.parametrize("at", [0, 150_000, 299_990])
def test_patched_stream_same_length_and_local(at: int) -> None:
    old = sample()
    stream = deflate(old)
    new = bytearray(old)
    new[at:at + 8] = bytes(range(200, 208))
    out, report = flashfit.Fitter(stream, bytes(new), base=0, limit=len(stream)).fit()
    assert len(out) == len(stream)
    assert zlib.decompress(out, -15) == bytes(new)
    assert len(report["sectors_stream"]) < len(stream) // flashfit.SECTOR
    changed = {i // flashfit.SECTOR for i in range(len(out)) if out[i] != stream[i]}
    assert changed == {int(s, 16) // flashfit.SECTOR for s in report["sectors_stream"]}


def test_unchanged_application_changes_nothing() -> None:
    data = sample(size=50_000)
    stream = deflate(data)
    out, report = flashfit.Fitter(stream, data, base=0, limit=len(stream)).fit()
    assert out == stream and report["sectors_total"] == 0


def test_frozen_region_is_refused() -> None:
    old = sample()
    stream = deflate(old)
    new = old[:-4] + b"\x01\x02\x03\x04"
    with pytest.raises(flashfit.NoFit, match="frozen"):
        flashfit.Fitter(stream, new, base=0, limit=len(stream) - 4096).fit()


def test_size_change_is_refused() -> None:
    data = sample(size=20_000)
    with pytest.raises(flashfit.NoFit):
        flashfit.Fitter(deflate(data), data + b"\x00")


@pytest.mark.skipif(not flashfit.DUMP.is_file(), reason="no Dell dump")
def test_dell_two_byte_patch_stays_in_one_stream_sector() -> None:
    stream = flashfit.stock_stream()
    app = bytearray(zlib.decompress(stream, -15))
    app[0x39805] ^= 0x01
    out, report = flashfit.Fitter(stream, bytes(app)).fit()
    assert zlib.decompress(out, -15) == bytes(app)
    assert len(report["sectors_stream"]) == 1
    last = flashfit.FROZEN_SECTOR - flashfit.STREAM_AT
    assert out[last:] == stream[last:]
