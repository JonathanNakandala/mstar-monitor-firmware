"""Bitmap pack: PNG sheets plus manifest, import with palette/size/format checks, byte-identical no-edit round trip."""

import json

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.codecs.resources import Bitmap, BitmapContainer
from mstarfw.formats import images
from mstarfw.image import bitmappack as bp
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

runner = CliRunner()


def cli(*args):
    return runner.invoke(app, [str(a) for a in args])


def write_img(tmp_path, data=None, name="in.bin"):
    p = tmp_path / name
    p.write_bytes(data or synthetic.build_image())
    return p


def bitmaps_of(path, part=0x810):
    return BitmapContainer.parse(FirmwareImage.parse(path.read_bytes()).part(part).content)


def test_export_writes_sheets_and_manifest(tmp_path):
    src = write_img(tmp_path)
    d = tmp_path / "pack"
    r = cli("bitmappack", "export", src, d, "--json")
    assert r.exit_code == 0, r.stdout + r.stderr
    assert validate(json.loads(r.stdout)) == []
    man = json.loads((d / bp.MANIFEST).read_text())
    rec = man["containers"][0]
    assert man["schema"] == bp.SCHEMA and rec["part"] == "0810" and rec["count"] == 4
    assert {(b["width"], b["height"], b["format_name"]) for b in rec["bitmaps"]} == {(8, 6, "ARGB1555"), (5, 5, "ARGB8888"), (7, 3, "ARGB4444"), (4, 4, "I8")}
    assert all({"id", "palette", "sha256", "round_trip", "x", "y"} <= b.keys() for b in rec["bitmaps"])
    w, h, _ = images.png_decode((d / rec["sheets"][0]["file"]).read_bytes())
    assert (w, h) == (rec["sheets"][0]["width"], rec["sheets"][0]["height"])
    assert cli("bitmappack", "export", src, d).exit_code == 3  # never into a non-empty directory


def test_import_without_edits_is_byte_identical(tmp_path):
    src = write_img(tmp_path)
    d, new = tmp_path / "pack", tmp_path / "new.bin"
    assert cli("bitmappack", "export", src, d).exit_code == 0
    r = cli("bitmappack", "import", src, d, "--out-image", new)
    assert r.exit_code == 0, r.stdout
    assert new.read_bytes() == src.read_bytes()


def edit_bitmap(d, index, fn):
    man = json.loads((d / bp.MANIFEST).read_text())
    rec = man["containers"][0]
    ent = rec["bitmaps"][index]
    f = d / rec["sheets"][ent["sheet"]]["file"]
    w, h, rgba = images.png_decode(f.read_bytes())
    buf = bytearray(rgba)
    for y in range(ent["height"]):
        for x in range(ent["width"]):
            o = ((ent["y"] + y) * w + ent["x"] + x) * 4
            buf[o : o + 4] = fn(x, y)
    f.write_bytes(images.png_encode(w, h, bytes(buf)))
    return ent


def test_edit_one_bitmap_changes_only_that_bitmap(tmp_path):
    src = write_img(tmp_path)
    d, new = tmp_path / "pack", tmp_path / "new.bin"
    cli("bitmappack", "export", src, d)
    edit_bitmap(d, 1, lambda x, y: bytes((255, 0, 0, 255)))  # ARGB8888: exact
    r = cli("bitmappack", "import", src, d, "--out-image", new, "--json")
    assert r.exit_code == 0, r.stdout
    assert json.loads(r.stdout)["data"]["unchanged"] == 3
    old, now = bitmaps_of(src), bitmaps_of(new)
    assert [b.data for i, b in enumerate(now.bitmaps) if i != 1] == [b.data for i, b in enumerate(old.bitmaps) if i != 1]
    assert now.bitmaps[1].pixels_rgba() == bytes((255, 0, 0, 255)) * 25
    out = FirmwareImage.parse(new.read_bytes())
    assert all(out.checks().values()) and out.part(0x109).blob() == FirmwareImage.parse(src.read_bytes()).part(0x109).blob()


def test_palette_warning_for_grey_bitmap_and_quantisation(tmp_path):
    src = write_img(tmp_path)
    d, new = tmp_path / "pack", tmp_path / "new.bin"
    cli("bitmappack", "export", src, d)
    edit_bitmap(d, 3, lambda x, y: bytes((200, 10, 10, 255)))  # I8 is a grey ramp: coloured pixels become luma
    edit_bitmap(d, 0, lambda x, y: bytes((200, 101, 7, 255)))  # ARGB1555 quantises
    r = cli("bitmappack", "import", src, d, "--out-image", new, "--json")
    d_ = json.loads(r.stdout)
    why = " ".join(w["why"] for w in d_["data"]["warnings"])
    assert "luma" in why and "quantised" in why and r.exit_code == 1 and new.exists()  # warnings exit 1, the file is written


def test_size_and_format_and_wrong_image_checks(tmp_path):
    src = write_img(tmp_path)
    d, new = tmp_path / "pack", tmp_path / "new.bin"
    cli("bitmappack", "export", src, d)
    man = json.loads((d / bp.MANIFEST).read_text())
    # a resized sheet
    f = d / man["containers"][0]["sheets"][0]["file"]
    w, h, rgba = images.png_decode(f.read_bytes())
    f.write_bytes(images.png_encode(w + 1, h, b"".join(rgba[y * w * 4:(y + 1) * w * 4] + bytes(4) for y in range(h))))
    r = cli("bitmappack", "import", src, d, "--out-image", new, "--json")
    assert r.exit_code == 1 and not new.exists() and "sheet" in r.stdout
    # a changed format in the manifest
    f.write_bytes(images.png_encode(w, h, rgba))
    man["containers"][0]["bitmaps"][0]["format"] = 4
    (d / bp.MANIFEST).write_text(json.dumps(man))
    r = cli("bitmappack", "import", src, d, "--out-image", new, "--json")
    assert r.exit_code == 1 and not new.exists() and "format" in r.stdout
    # another image
    man["containers"][0]["bitmaps"][0]["format"] = 1
    (d / bp.MANIFEST).write_text(json.dumps(man))
    other = write_img(tmp_path, synthetic.build_image({0x810: synthetic.make_bitmaps(seed=9), 0x820: synthetic.make_strings()}), "other.bin")
    assert cli("bitmappack", "import", other, d, "--out-image", tmp_path / "o.bin").exit_code == 3


def test_resources_that_cannot_round_trip_are_reported(tmp_path):
    # ARGB1555 pixel with alpha bit set but low colour bits that decode/encode identically; ARGB4444 is exact; I8 exact.
    # An empty bitmap cannot round trip.
    c = BitmapContainer(b"MST\0" + bytes(0x3C), [Bitmap(2, 2, 1, bytes(8)), Bitmap(0, 4, 3, b"")], 8).serialise()
    src = write_img(tmp_path, synthetic.build_image({0x810: c, 0x820: synthetic.make_strings()}))
    r = cli("bitmappack", "check", src, "--json")
    d = json.loads(r.stdout)
    assert [x["id"] for x in d["data"]["cannot_round_trip"]] == ["0810:1"] and r.exit_code == 1
    d2 = tmp_path / "pack"
    assert cli("bitmappack", "export", src, d2).exit_code == 1
    assert cli("bitmappack", "import", src, d2, "--out-image", tmp_path / "n.bin").exit_code == 1  # warn finding, but identical
    assert (tmp_path / "n.bin").read_bytes() == src.read_bytes()


def test_layout_wraps_rows_and_sheets():
    pos, sheets = bp.layout([(1500, 10), (1000, 20), (100, 5000), (50, 50)])
    assert pos[0] == (0, 0, 0) and pos[1] == (0, 0, 10)
    assert pos[2][0] == 1 and pos[3][0] == 1 and len(sheets) == 2


@pytest.mark.needs_dump
def test_every_real_image_with_bitmaps_round_trips_without_edits(real_image, tmp_path):
    label, data = real_image
    img = FirmwareImage.parse(data)
    if not bp.bitmap_partitions(img):
        pytest.skip(f"{label}: no bitmap partitions")
    src = write_img(tmp_path, data)
    d, new = tmp_path / "pack", tmp_path / "new.bin"
    r = cli("bitmappack", "export", src, d, "--json")
    assert r.exit_code in (0, 1), r.stdout[-300:]
    man = json.loads((d / bp.MANIFEST).read_text())
    r = cli("bitmappack", "import", src, d, "--out-image", new)
    assert r.exit_code in (0, 1) and new.read_bytes() == data, (label, [c["part"] for c in man["containers"]])
