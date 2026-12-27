import random
import zlib

import pytest

from mstarfw.codecs import deflate
from mstarfw.core.errors import FormatError


def samples():
    rnd = random.Random(5)
    yield b""
    yield b"a"
    yield bytes(rnd.randrange(256) for _ in range(3000))  # incompressible
    yield (b"abcabcabd" * 500)
    yield bytes(rnd.randrange(4) for _ in range(20000))
    yield bytes(70000)


@pytest.mark.parametrize("level", [0, 1, 5, 9])
@pytest.mark.parametrize("strategy", [zlib.Z_DEFAULT_STRATEGY, zlib.Z_FIXED, zlib.Z_HUFFMAN_ONLY])
def test_replay_is_exact_and_expand_matches_zlib(level, strategy):
    for content in samples():
        stream = deflate.compress(content, deflate.ZlibParams(level, 8, strategy))
        parsed = deflate.parse(stream)
        assert deflate.emit(parsed) == stream
        assert deflate.expand(parsed) == content
        assert deflate.inflate(stream) == (content, len(stream))


def test_compress_decompress_roundtrip_all_levels():
    content = bytes(random.Random(1).randrange(8) for _ in range(5000))
    for p in deflate.SEARCH_QUICK:
        assert deflate.inflate(deflate.compress(content, p))[0] == content


def test_search_finds_exact_zlib_parameters():
    content = b"hello world " * 300
    stream = deflate.compress(content, deflate.ZlibParams(6, 9))
    res = deflate.search(content, stream)
    assert res.exact is not None and deflate.compress(content, res.exact) == stream


def test_search_reports_closest_when_not_zlib():
    content = bytes(random.Random(2).randrange(5) for _ in range(4000))
    stream = deflate.compress(content, deflate.ZlibParams(9, 8, wbits=9))
    stream = deflate.emit(deflate.parse(stream))  # same bytes; now fake a foreign encoder by splitting the content
    res = deflate.search(content, stream[:-1] + bytes([stream[-1] ^ 0x80]), [deflate.ZlibParams(1, 1)])
    assert res.exact is None and res.tried == 1


def test_truncated_and_garbage_streams_raise():
    stream = deflate.compress(b"x" * 1000)
    with pytest.raises(FormatError):
        deflate.inflate(stream[:-3])
    with pytest.raises(FormatError):
        deflate.parse(stream[:3])
    with pytest.raises(FormatError):
        deflate.inflate(b"\xff\xff\xff\xff")
