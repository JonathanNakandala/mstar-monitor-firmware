import random

import pytest

from mstarfw import synthetic
from mstarfw.codecs import REGISTRY, get, resources
from mstarfw.core.errors import FormatError, MstarfwError
from mstarfw.formats import images


@pytest.mark.parametrize("align", [8, 1])
def test_bitmap_container_roundtrip(align):
    data = synthetic.make_bitmaps(align=align)
    c = resources.BitmapContainer.parse(data)
    assert c.serialise() == data and c.align == align


@pytest.mark.parametrize("fmt", [1, 2, 3, 4])
def test_pixel_formats_roundtrip_through_rgba(fmt):
    rnd = random.Random(fmt)
    n = resources.BYTES_PER_PIXEL[fmt]
    raw = bytes(rnd.randrange(256) for _ in range(6 * 5 * n))
    if fmt == 1:  # alpha is one bit: bit 15 is the only alpha information
        raw = bytes(b for b in raw)
    b = resources.Bitmap(6, 5, fmt, raw)
    assert resources.Bitmap.from_rgba(6, 5, fmt, b.pixels_rgba()).data == raw


def test_png_roundtrip_exact():
    b = resources.Bitmap(5, 5, 4, bytes(random.Random(1).randrange(256) for _ in range(100)))
    png = images.bitmap_to_png(b)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert images.png_to_bitmap(png, 4, (5, 5)).data == b.data
    with pytest.raises(FormatError):
        images.png_to_bitmap(png, 4, (6, 5))


def test_replace_bitmap_keeps_size_and_roundtrips():
    c = resources.BitmapContainer.parse(synthetic.make_bitmaps())
    old = c.bitmaps[1]
    new = resources.Bitmap(old.width, old.height, old.fmt, bytes(len(old.data)))
    c.replace(1, new)
    again = resources.BitmapContainer.parse(c.serialise())
    assert again.bitmaps[1].data == new.data and again.bitmaps[0].data == c.bitmaps[0].data
    with pytest.raises(FormatError):
        c.replace(0, resources.Bitmap(1, 1, 1, b"\0\0"))


def test_strings_and_font_roundtrip():
    s = synthetic.make_strings()
    sc = resources.StringContainer.parse(s)
    assert sc.serialise() == s and sc.text(0, 0)
    f = synthetic.make_font()
    font = resources.Font.parse(f)
    assert font.serialise() == f and font.index(0x41) == 0 and font.index(0x7A) is None
    rows = font.glyph_pixels(0)
    assert font.pack_glyph(rows) == font.glyphs[0]
    assert images.font_sheet_png(font)[:4] == b"\x89PNG"


def test_registry_codecs_report_exact():
    for name, data in (("mst-bitmaps", synthetic.make_bitmaps()), ("mst-strings", synthetic.make_strings()),
                       ("tnof-font", synthetic.make_font())):
        rep = get(name).roundtrip_report(data)
        assert rep.exact and rep.original_size == rep.encoded_size
    from mstarfw.codecs import deflate

    stream = deflate.compress(b"abc" * 100, deflate.ZlibParams(9, 8))
    assert get("deflate").roundtrip_report(stream).exact
    assert set(REGISTRY) == {"deflate", "gzip133", "mst-bitmaps", "mst-strings", "tnof-font"}
    with pytest.raises(MstarfwError):
        get("nope")


def test_detect_and_rejects():
    assert resources.detect(synthetic.make_bitmaps()) == "mst-bitmaps"
    assert resources.detect(synthetic.make_strings()) == "mst-strings"
    assert resources.detect(synthetic.make_font()) == "tnof-font"
    assert resources.detect(b"junk") is None
    with pytest.raises(FormatError):
        resources.BitmapContainer.parse(b"MST\0" + bytes(100))
    with pytest.raises(FormatError):
        resources.Font.parse(b"\0" * 200)
