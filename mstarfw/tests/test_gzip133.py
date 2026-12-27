"""gzip 1.3.3 deflate (the stock MStar compressor).

Goldens marked `golden` were produced by running the vendor `mscompress -c -u 0 -9` in the locked-down container on
the synthetic inputs generated here (no vendor bytes are stored). Real-image checks read the dumps in place.
"""

import hashlib
import random
import struct
import zlib

import pytest

from mstarfw.codecs import deflate, get, gzip133
from mstarfw.core import containers
from mstarfw.image import extract


@pytest.fixture(params=["python", "rust"])
def core(request, monkeypatch):
    """Run the test once per gzip133 core: the pure Python oracle and the shared Rust one must both pass."""
    if request.param == "rust" and gzip133._native is None:
        pytest.skip("mstar_native with the gzip133 core is not built")
    monkeypatch.setenv("MSTAR_GZIP_CORE", request.param)
    return request.param


@pytest.fixture(params=["rust", pytest.param("python", marks=pytest.mark.slow)])
def core_real(request, monkeypatch):
    """As `core`, for the real-image streams: the Python run (the oracle against the vendor's bytes) is a slow test."""
    if request.param == "rust" and gzip133._native is None:
        pytest.skip("mstar_native with the gzip133 core is not built")
    monkeypatch.setenv("MSTAR_GZIP_CORE", request.param)
    return request.param


def mix(n: int, seed: int, alpha: int = 16) -> bytes:
    rnd = random.Random(seed)
    words = [bytes(rnd.randrange(alpha) for _ in range(rnd.randrange(2, 40))) for _ in range(300)]
    out = bytearray()
    while len(out) < n:
        out += rnd.choice(words) if rnd.random() < 0.7 else bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 9)))
    return bytes(out[:n])


def samples():
    rnd = random.Random(5)
    yield b""
    yield b"a"
    yield b"ab" * 5000
    yield bytes(rnd.randrange(256) for _ in range(3000))  # stored block
    yield bytes(rnd.randrange(256) for _ in range(140000))  # stored blocks across two window slides
    yield bytes(100000)
    yield mix(90000, 1)
    yield mix(200000, 2, 4)


@pytest.mark.parametrize("level", [9, 6, 4])
def test_round_trips_through_zlib_inflate(level, core):
    for content in samples():
        stream = gzip133.compress(content, level)
        assert deflate.inflate(stream) == (content, len(stream))
        assert zlib.decompressobj(-15).decompress(stream) == content


def test_mscompress_wrapper_layout(core):
    out = gzip133.compress_mscompress(b"hello hello hello")
    assert out[-2:] == b"\xbe\xef" and struct.unpack("<I", out[-6:-2])[0] == 17
    assert deflate.inflate(out[:-6])[0] == b"hello hello hello"


def test_one_byte_golden(core):
    # mscompress -c -u 0 -9 on the single byte a5: static block, size 1, BE EF
    assert gzip133.compress_mscompress(b"\xa5").hex() == "5b0a0001000000beef"


def test_random_small_goldens(core):
    rnd = random.Random(7)
    expect = {
        2: "f33d050002000000beef",
        3: "935035000003000000beef",
    }
    for k in (1, 2, 3):
        data = bytes(rnd.randrange(256) for _ in range(k))
        if k in expect:
            assert gzip133.compress_mscompress(data).hex() == expect[k]


MSCOMPRESS_GOLDENS = [  # expected output size and sha256 of the output for mix(*args): declared digests, not data
    {"args": (90000, 1), "size": 22643, "sha256": "c4c4cff760103e32a4b41fb51ecf53201472014df76cef994d05b2d4bef48ea1"},
    {"args": (200000, 2, 4), "size": 44737, "sha256": "8a3206e8a6d6225699bec4fc9d59d13b0a0f25039418b3d785c934a67183db1c"},
    {"args": (400000, 3, 2), "size": 80051, "sha256": "d316260c407451e7b40aea29fa9756778d053615447905eb62c5d9c38593bb22"},
]


@pytest.mark.parametrize("case", MSCOMPRESS_GOLDENS, ids=lambda c: "x".join(map(str, c["args"])))
def test_mscompress_goldens(case, core):
    out = gzip133.compress_mscompress(mix(*case["args"]))
    assert len(out) == case["size"] and hashlib.sha256(out).hexdigest() == case["sha256"]


def test_differs_from_zlib_block_structure(core):
    # zlib level 9 writes equal blocks; gzip splits every 4,096 symbols when the output is under half the input
    content = mix(400000, 3, 2)
    blocks = deflate.parse(gzip133.compress(content)).blocks
    assert len(blocks) > 1 and all(len(b.symbols) <= 32767 for b in blocks)


def test_codec_registry(core):
    c = get("gzip133")
    stream = gzip133.compress(mix(5000, 4))
    rep = c.roundtrip_report(stream)
    assert rep.exact and rep.method == "gzip133"


def test_verify_still_rebuilds_the_synthetic_image(synth):
    rep = extract.verify_image(synth)
    assert rep.identical
    assert all(p.method in ("zlib", "gzip133", "raw", "opaque", "replay") for p in rep.parts)


@pytest.mark.needs_dump
@pytest.mark.parametrize("ident", [0x110, 0x111, 0x112, 0x120, 0x121, 0x122, 0x820], ids=lambda i: f"{i:04x}")
def test_dell_small_partitions_reproduce(dell_bytes, core_real, ident):
    # one case per partition (was one loop over all seven), same inputs and the same assertion
    p = containers.parse_image(dell_bytes).partitions[ident]
    assert gzip133.compress(p.content) == p.stream, f"{ident:04x}"


@pytest.mark.needs_dump
@pytest.mark.slow
def test_dell_large_streams_reproduce(dell_bytes, core_real):
    img = containers.parse_image(dell_bytes)
    for ident in (0x810, 0x880):
        p = img.partitions[ident]
        assert gzip133.compress(p.content) == p.stream, f"{ident:04x}"
    assert gzip133.compress(img.app_content) == img.app_stream
