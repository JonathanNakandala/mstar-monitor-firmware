"""Golden tests on the real images; skipped when the files are absent."""

import pytest

from mstarfw.codecs import resources
from mstarfw.core import containers
from mstarfw.image import extract

pytestmark = pytest.mark.needs_dump


def test_dell_parse_and_resource_roundtrips(dell_bytes):
    img = containers.parse_image(dell_bytes)
    assert all(img.checks.values()) and len(img.partitions) == 11
    assert containers.assemble(img, {}) == dell_bytes
    kinds = {i: resources.detect(p.content) for i, p in img.partitions.items() if p.content}
    assert kinds[0x810] == kinds[0x880] == "mst-bitmaps" and kinds[0x820] == "mst-strings" and kinds[0x111] == "tnof-font"
    for i, p in img.partitions.items():
        k = kinds.get(i)
        if k:
            cls = {"mst-bitmaps": resources.BitmapContainer, "mst-strings": resources.StringContainer, "tnof-font": resources.Font}[k]
            assert cls.parse(p.content).serialise() == p.content
    logo = resources.BitmapContainer.parse(img.partitions[0x880].content)
    assert len(logo.bitmaps) == 24 and logo.align == 8 and logo.tail == b""
    assert (logo.bitmaps[0].width, logo.bitmaps[0].fmt, logo.bitmaps[10].width, logo.bitmaps[10].fmt) == (443, 1, 222, 4)


def test_dell_replay_is_exact_for_every_stream(dell_bytes):
    from mstarfw.codecs import deflate

    img = containers.parse_image(dell_bytes)
    for p in img.partitions.values():
        if p.stream and len(p.stream) < 100000:
            assert deflate.replay(p.stream) == p.stream


def test_dell_replace_unchanged_content_keeps_image(dell_bytes):
    img = containers.parse_image(dell_bytes)
    out, rep = extract.replace_partition(dell_bytes, 0x820, img.partitions[0x820].content, acknowledge_possible_signature=True)
    assert out == dell_bytes  # zlib level 9 reproduces 0820 exactly


@pytest.mark.slow
def test_dell_verify_whole_image(dell_bytes):
    r = extract.verify_image(dell_bytes)
    assert r.identical
    methods = {p.ident: p.method for p in r.parts}
    # the stock compressor is gzip 1.3.3: every stream is reproduced from its content, none by replay
    assert methods["0110"] == methods["0820"] == methods["0880"] == "gzip133"
    assert r.application.method == "gzip133" and "replay" not in methods.values()


def test_lg_image_parses_and_rebuilds(lg_bytes):
    img = containers.parse_image(lg_bytes)
    assert all(img.checks.values()) and len(img.partitions) == 24
    assert img.descriptor_at == 0x11000 and img.table_at == 0x33080
    assert containers.assemble(img, {}) == lg_bytes
