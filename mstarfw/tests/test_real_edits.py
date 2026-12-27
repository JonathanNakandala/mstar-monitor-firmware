"""Edits on the REAL images (Dell flash dump, LG, KTC): budgets, gap fill, signature trailer, shifting, bitmaps.

Slow tier (MSTARFW_SLOW=1); skipped when the image is absent. Everything is written under tmp_path; the dump is only read.
"""

import random

import pytest
from PIL import Image

from imagelib import DELL, KTC, LG
from mstarfw.codecs.resources import BitmapContainer, StringContainer
from mstarfw.core.errors import RefusedError
from mstarfw.image import bitmappack as bp
from mstarfw.image import edit, fit, fixcrc, identify, preflight, tree
from mstarfw.image.model import FirmwareImage

pytestmark = [pytest.mark.slow, pytest.mark.needs_dump]
BRIGHTNESS = 41  # English "Brightness" in Dell 0820


@pytest.fixture(scope="module")
def dell():
    if not DELL.exists():
        pytest.skip("Dell flash dump absent")
    return FirmwareImage.read(DELL)


def verdicts(data, ref):
    return {c.id: c.status for c in preflight.run(data, ref)}


def string_edit(d, text):
    f = d / "parts/0820.bin"
    c = StringContainer.parse(f.read_bytes())
    c.languages[0][BRIGHTNESS] = (text + "\0").encode("utf-16-le")
    f.write_bytes(c.serialise())


def test_dell_string_edit_stays_in_its_slot(dell, tmp_path):
    ref = dell.to_bytes()
    tree.unpack(dell, tmp_path / "t", source=str(DELL))
    string_edit(tmp_path / "t", "Brt")  # shorter: the stream shrinks and zero padding fills the slot
    with pytest.raises(RefusedError, match="signature"):
        tree.pack(tmp_path / "t", dell)
    res = tree.pack(tmp_path / "t", dell, acknowledge_possible_signature=True)
    new, data = res.image, res.image.to_bytes()
    assert len(data) == len(ref) == 16 << 20 and new.layout_of() == dell.layout_of() and all(new.checks().values())
    assert new.part(0x820).length == dell.part(0x820).length and new.part(0x820).content != dell.part(0x820).content
    for i in (0x109, 0x817 if dell.has_part(0x817) else 0x109, 0xD000):
        assert new.part(i).blob() == dell.part(i).blob()
    assert [p.blob() for p in new.parts if p.ident != 0x820] == [p.blob() for p in dell.parts if p.ident != 0x820]
    assert new.app.content == dell.app.content and new.rest == dell.rest and not fixcrc.stale(data)
    pad = new.part(0x820).blob()[len(new.part(0x820).stream) + 6:-2]
    assert set(pad) <= {0}
    # checksums that change: the 0820 CRC-16 and the trailer CRC-32 only; the descriptor CRC (boot range) stays
    assert new.descriptor_at == dell.descriptor_at and new.head == dell.head
    verdict = verdicts(data, ref)
    assert verdict["write-plan"] == preflight.FAIL  # the trailer sector 0x2c2000 holds the new CRC-32: a programmer is needed
    assert {k: v for k, v in verdict.items() if k != "write-plan"} == {k: preflight.PASS for k in verdict if k != "write-plan"}


def test_dell_growth_past_the_slot_is_an_error(dell, tmp_path):
    tree.unpack(dell, tmp_path / "t", source=str(DELL))
    string_edit(tmp_path / "t", "Brightness " + "extra words " * 40)
    with pytest.raises(RefusedError, match=r"partition 0820 overflows its budget by \d+ bytes \(compressed size \d+, slot 23312\)"):
        tree.pack(tmp_path / "t", dell, acknowledge_possible_signature=True)
    with pytest.raises(RefusedError, match="after trying"):  # no other encoding saves 24 bytes of this content
        tree.pack(tmp_path / "t", dell, acknowledge_possible_signature=True, fit_enabled=True)


def test_dell_application_shrink_pads_the_gap_with_zero(dell, tmp_path):
    ref = dell.to_bytes()
    tree.unpack(dell, tmp_path / "t", source=str(DELL))
    a = bytearray((tmp_path / "t/application.bin").read_bytes())
    mid = len(a) // 2
    a[mid : mid + 6144] = bytes(6144)
    (tmp_path / "t/application.bin").write_bytes(bytes(a))
    res = tree.pack(tmp_path / "t", dell, acknowledge_possible_signature=True)
    new, data = res.image, res.image.to_bytes()
    saved = len(dell.app.stream) - len(new.app.stream)
    assert saved > 0 and len(new.gap) == len(dell.gap) + saved and set(new.gap) == {0}
    assert new.layout_of() == dell.layout_of() and len(data) == len(ref) and all(new.checks().values())
    changed = [i for i in range(0, 0x30000) if data[i] != ref[i]]  # the descriptor words: load end, end, boot CRC-32
    assert changed and all(dell.descriptor_at <= i < dell.descriptor_at + 0x40 for i in changed) and len(changed) <= 12
    v = verdicts(data, ref)
    assert v["boot-range"] == preflight.FAIL and v["write-plan"] == preflight.FAIL and v["partition-table"] == preflight.PASS
    assert v["opaque-partitions"] == preflight.PASS and v["signature"] == preflight.PASS


def test_dell_application_growth_uses_zlib_only_with_fit(dell, tmp_path):
    tree.unpack(dell, tmp_path / "t", source=str(DELL))
    a = bytearray((tmp_path / "t/application.bin").read_bytes())
    off = a.index(bytes(512))
    rnd = random.Random(7)
    a[off : off + 400] = bytes(rnd.randrange(256) for _ in range(400))
    (tmp_path / "t/application.bin").write_bytes(bytes(a))
    with pytest.raises(RefusedError, match="application overflows its budget by"):
        tree.pack(tmp_path / "t", dell, acknowledge_possible_signature=True)
    res = tree.pack(tmp_path / "t", dell, acknowledge_possible_signature=True, fit_enabled=True)
    n = res.notes[0]
    assert n["method"].startswith("zlib") and n["stream"] <= n["slot"] < n["stock_size"]
    assert res.image.layout_of() == dell.layout_of() and all(res.image.checks().values()) and res.image.app.content == bytes(a)


def test_dell_partition_shift_is_visible_to_preflight(dell, tmp_path):
    ref = dell.to_bytes()
    c = StringContainer.parse(dell.part(0x820).content)
    c.languages[0][BRIGHTNESS] = ("Brightness " + "extra words " * 40 + "\0").encode("utf-16-le")
    res = edit.replace_partition(dell, 0x820, c.serialise(), allow_resize=True, acknowledge_possible_signature=True)
    data = res.image.to_bytes()
    moved = {k for k, v in res.image.layout_of().items() if v[0] != dell.layout_of()[k][0]}
    assert moved == {0x880, 0xD000} and len(data) > len(ref) and all(res.image.checks().values())
    v = verdicts(data, ref)
    assert v["sizes"] == preflight.FAIL and v["boot-range"] == preflight.FAIL  # the partition table lies inside the boot-checked range
    assert v["partition-table"] == preflight.PASS and v["opaque-partitions"] == preflight.PASS


def sheet_pixel(folder, man, part, index, dx=3, dy=3):
    rec = next(r for r in man["containers"] if r["part"] == part)
    b = rec["bitmaps"][index]
    f = folder / rec["sheets"][b["sheet"]]["file"]
    im = Image.open(f).convert("RGBA")
    im.putpixel((b["x"] + dx, b["y"] + dy), (255, 0, 0, 255))
    im.save(f)


def recolour(img, tmp_path, part, index):
    folder = tmp_path / "pack"
    man = bp.export_pack(img, folder)
    assert not man["cannot_round_trip"]
    sheet_pixel(folder, man, part, index)
    return bp.import_pack(img, folder, acknowledge_possible_signature=True)


def untouched_bitmaps_identical(old, new, ident, index):
    a, b = BitmapContainer.parse(old.part(ident).content), BitmapContainer.parse(new.part(ident).content)
    assert len(a.bitmaps) == len(b.bitmaps)
    for i, (x, y) in enumerate(zip(a.bitmaps, b.bitmaps)):
        assert (x.data == y.data) == (i != index), i
    assert a.align == b.align and a.tail == b.tail


def test_dell_bitmap_pixel_recolour_recompresses_into_its_slot(dell, tmp_path):
    res = recolour(dell, tmp_path, "0810", 5)  # a 16x16 ARGB1555 icon
    assert [c["id"] for c in res.changed] == ["0810:5"] and res.unchanged == 192 and not res.problems
    b = res.budgets[0]
    assert b["part"] == "0810" and b["slot"] == 81688 and b["stream"] <= b["slot"] - fit.OVERHEAD and b["method"] == "gzip133-9"
    new = res.image
    untouched_bitmaps_identical(dell, new, 0x810, 5)
    assert new.layout_of() == dell.layout_of() and len(new.to_bytes()) == 16 << 20 and all(new.checks().values())
    assert new.part(0x880).blob() == dell.part(0x880).blob() and new.app.content == dell.app.content


def test_dell_bitmap_noise_does_not_fit_even_with_fit(dell, tmp_path):
    folder = tmp_path / "pack"
    man = bp.export_pack(dell, folder)
    rec = next(r for r in man["containers"] if r["part"] == "0810")
    b = rec["bitmaps"][19]  # 504x198, 199 KB raw
    f = folder / rec["sheets"][b["sheet"]]["file"]
    im = Image.open(f).convert("RGBA")
    rnd = random.Random(3)
    for y in range(b["height"] // 4):
        for x in range(b["width"] // 2):
            im.putpixel((b["x"] + x, b["y"] + y), (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256), 255))
    im.save(f)
    with pytest.raises(RefusedError, match="overflows its slot by"):
        bp.import_pack(dell, folder, acknowledge_possible_signature=True)
    with pytest.raises(RefusedError, match="overflows its slot by"):
        bp.import_pack(dell, folder, acknowledge_possible_signature=True, fit_enabled=True)


def test_dell_zlib_beats_gzip133_on_the_bitmap_partition(dell):
    p = dell.part(0x810)
    f = fit.fit_stream(p.content, len(p.stream) - 500)  # an edit that needs 500 bytes less than the stock stream
    assert f.fits and f.method.startswith("zlib") and len(f.stream) < len(p.stream) - 500


@pytest.fixture(scope="module")
def lg():
    if LG is None or not LG.exists():
        pytest.skip("LG image absent")
    return FirmwareImage.parse(identify.read_firmware(LG))


def test_lg_0819_bitmap_recolour(lg, tmp_path):
    res = recolour(lg, tmp_path, "0819", 0)
    assert len(res.changed) == 1 and not res.problems
    b = res.budgets[0]
    assert b["stream"] <= b["slot"] - fit.OVERHEAD
    new = res.image
    untouched_bitmaps_identical(lg, new, 0x819, 0)
    assert new.layout_of() == lg.layout_of() and all(new.checks().values())
    assert [p.blob() for p in new.parts if p.ident != 0x819] == [p.blob() for p in lg.parts if p.ident != 0x819]


def test_lg_update_package_keep_layout_uses_the_95k_gap(lg, tmp_path):
    tree.unpack(lg, tmp_path / "t", source="lg")
    a = bytearray((tmp_path / "t/application.bin").read_bytes())
    rnd = random.Random(2)
    off = a.index(bytes(256))
    a[off : off + 3000] = bytes(rnd.randrange(256) for _ in range(3000))
    (tmp_path / "t/application.bin").write_bytes(bytes(a))
    kept = tree.pack(tmp_path / "t", lg, keep_layout=True, fit_enabled=True).image
    assert kept.layout_of() == lg.layout_of() and len(kept.to_bytes()) == len(lg.to_bytes()) and all(kept.checks().values())
    assert len(kept.gap) < len(lg.gap)
    shifted = tree.pack(tmp_path / "t", lg).image  # default for an update package: the writer repacks, later partitions move
    assert shifted.layout_of() != lg.layout_of()


def test_ktc_font_edit_in_place(tmp_path):
    if not KTC.exists():
        pytest.skip("KTC image absent")
    base = FirmwareImage.read(KTC)
    tree.unpack(base, tmp_path / "t", source="ktc")
    f = tmp_path / "t/parts/0112.bin"
    b = bytearray(f.read_bytes())
    b[len(b) // 2] ^= 0xFF
    f.write_bytes(bytes(b))
    new = tree.pack(tmp_path / "t", base, keep_layout=True).image
    assert new.layout_of() == base.layout_of() and new.part(0x112).content == bytes(b) and all(new.checks().values())
    for i in (0x817, 0x827):
        assert new.part(i).blob() == base.part(i).blob()


def test_every_real_image_budgets_are_consistent(real_image, golden):
    label, data = real_image
    img = FirmwareImage.parse(data)
    rows = fit.slot_budgets(img)
    assert rows[0]["id"] == "application" and rows[0]["free"] == len(img.gap)
    for r in rows[1:]:
        if r["kind"] == "compressed":
            assert r["free"] >= 0 and r["slot"] == r["stored"] and r["max_stream"] == r["slot"] - fit.OVERHEAD, (label, r)
    text = "\n".join(f"{r['id']:12} {r['kind']:10} stored={r['stored']:<8} slot={r['slot']!s:<8} free={r['free']:<6} max_stream={r['max_stream']}" for r in rows)
    if golden.ships(f"budgets/{label}"):
        golden.compare(f"budgets/{label}", text)
    golden.assert_ok()
