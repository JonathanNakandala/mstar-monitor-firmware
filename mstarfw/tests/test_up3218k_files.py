"""Files built like the Dell UP3218K's: a trailer CRC-32 field of zeros, a table row that is not used, a partition whose length is
in its own header, and a CRC-32 of the whole file in the last four bytes. And the mark on changed files of a monitor without a
write policy. Made-up images; the records of the real files are tested as data."""

import csv
import json
import struct

import pytest
from typer.testing import CliRunner

from mstarfw import protected, protected_layout, synthetic
from mstarfw.build import fields
from mstarfw.build import verify as build_verify
from mstarfw.cli import app
from mstarfw.codecs import deflate
from mstarfw.core import containers, tablequirks, trailer
from mstarfw.core.checksums import crc32_boot
from mstarfw.image import access, bootareas, components, edit, emulator_only, fixcrc, flashplan, layout, leftout, toolchain
from mstarfw.image.model import FirmwareImage
from mstarfw.report import Report

runner = CliRunner()
MONITOR = "dell-up3218k"
UNSET = tablequirks.UNSET


def run(*args, code=0):
    r = runner.invoke(app, [str(a) for a in args])
    assert r.exit_code == code, r.output
    return r.stdout


def report(*args, code=0):
    return json.loads(run(*args, "--json", code=code))


def close(data) -> bytes:
    """Boot CRC-32 and the CRC-32 of the whole file, for a file changed by hand."""
    b = bytearray(data)
    d = struct.unpack_from("<12I", b, 0x10000)
    struct.pack_into("<I", b, 0x10014, crc32_boot(bytes(b[d[0]:d[3]])))
    b[-4:] = crc32_boot(bytes(b[:-4])).to_bytes(4, "big")
    return bytes(b)


def make() -> bytes:
    data = bytearray(fields.apply(synthetic.build_image()))
    at = layout.scan(bytes(data)).trailer_at
    data[at:] = bytes(4 + 64)
    data[0xFF00:0xFF07] = b"MST9U4 "
    table, content = 0x32080, b"LOOSE-PARTITION " * 40
    blob = containers.build_partition_blob(deflate.compress(content, deflate.ZlibParams(9, 8)), len(content))
    n = struct.unpack_from(">H", data, table + 12)[0]
    last = table + 14 + 11 * (n - 1)  # d000 stays the last row, behind the two special ones, as in the real files
    end_row = bytes(data[last:last + 11])
    struct.pack_into(">HIIB", data, last, 0x7777, UNSET, UNSET, 0xCC)
    struct.pack_into(">HIIB", data, last + 11, 0x0881, len(data), UNSET, 0xCC)
    data[last + 22:last + 37] = end_row + bytes.fromhex("f000cccc")
    struct.pack_into(">H", data, table + 12, n + 2)
    return close(data + struct.pack(">I", len(blob)) + b"\4" + bytes(7) + tablequirks.HEADER_MAGIC + blob + bytes(4))


@pytest.fixture(scope="module")
def image() -> bytes:
    return make()


@pytest.fixture
def listed(monkeypatch, image):
    """`image` has the layout of a listed file of the UP3218K, a monitor without a write policy."""
    e = next(e for e in layout.scan(image).entries if e.ident == 0x109)
    row = protected.Range(MONITOR, "t", "hdcp", "partition", "flash", "0109", e.address, e.address + e.length, "test")
    doc = protected.FamilyData(MONITOR, (), "", (protected.ImageEntry("t", None, 0x30080, 0x32080, (row,)),), (), ())
    monkeypatch.setattr(protected_layout, "layout_docs", lambda: (doc,))
    return image


@pytest.fixture
def path(tmp_path, listed):
    p = tmp_path / "fw.bin"
    p.write_bytes(listed)
    return p


@pytest.fixture
def font(tmp_path, image):
    p = tmp_path / "font.bin"
    c = bytearray(FirmwareImage.parse(image).part(0x110).content)
    c[-1] ^= 1
    p.write_bytes(c)
    return p


def fits(data: bytes, image: bytes) -> None:
    """Both plain checksums are as the original uses them, and the two special rows are untouched."""
    at = layout.scan(image).trailer_at
    assert data != image and len(data) == len(image) and data[at:at + 4] == bytes(4)
    assert int.from_bytes(data[-4:], "big") == crc32_boot(data[:-4])
    assert layout.scan(data).quirks == layout.scan(image).quirks


# -- packing and building again ------------------------------------------------------------------------------------------------


def test_packing_again_gives_the_same_file(tmp_path, image, path):
    assert FirmwareImage.parse(image).to_bytes() == image and containers.parse_image(image).data == image
    run("unpack", path, tmp_path / "x")
    run("pack", tmp_path / "x", tmp_path / "same.bin")
    assert (tmp_path / "same.bin").read_bytes() == image


def test_a_used_trailer_field_is_computed_and_an_unused_one_stays_zero(image):
    plain = synthetic.build_image()
    at = layout.scan(plain).trailer_at
    c = bytearray(FirmwareImage.parse(plain).part(0x110).content)
    c[-1] ^= 1
    new = edit.replace_partition(FirmwareImage.parse(plain), 0x110, bytes(c)).image.to_bytes()
    at = layout.scan(new).trailer_at
    assert new[at:at + 4] == crc32_boot(new[:at]).to_bytes(4, "big") != bytes(4)
    fits(edit.replace_partition(FirmwareImage.parse(image), 0x110, bytes(c)).image.to_bytes(), image)


def test_zeros_before_something_like_a_signature_are_a_damaged_field():
    data = bytearray(synthetic.build_image(signature=True))
    at = layout.scan(bytes(data)).trailer_at
    data[at:at + 4] = bytes(4)
    assert not trailer.unused(bytes(data), at)
    assert next(f for f in fixcrc.inspect(bytes(data)) if f.label == "trailer").state == "stale"


def test_build_leaves_the_unused_row_alone(tmp_path, image, path):
    assert fields.apply(image) == image
    run("build", "init", path, tmp_path / "m.json")
    doc = json.loads((tmp_path / "m.json").read_text())
    assert doc["target"]["family"] == MONITOR and "never flash" in doc["emulator_only"]
    run("build", "run", tmp_path / "m.json", tmp_path / "b.bin", "--base", path)
    assert (tmp_path / "b.bin").read_bytes() == image


@pytest.fixture
def damaged(image) -> bytes:
    """What `build run` used to write: the address of d000 in the unused row, with checksums that fit."""
    rows = containers.partition_entries(image, 0x32080)
    b = bytearray(image)
    at = 0x32080 + 14 + 11 * next(i for i, e in enumerate(rows) if e.ident == 0x7777)
    struct.pack_into(">I", b, at + 2, next(e.address for e in rows if e.ident == 0xD000))
    return close(b)


def test_check_names_a_row_that_a_wrong_build_changed(tmp_path, damaged, path):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(damaged)
    found = [f for f in report("check", bad, code=1)["findings"] if f["code"].startswith("table-row-") and f["severity"] == "warn"]
    assert len(found) == 1 and "7777" in found[0]["message"]
    assert "[WARN] table-row" not in run("check", path, code=1)


def test_build_verify_compares_the_rows_with_the_original(image, damaged):
    def rows(data):
        return next(r for r in build_verify.verify(data, stock=image)["checks"] if r["id"] == "V01-structure")

    assert rows(image)["status"] == "pass"
    assert rows(damaged)["status"] == "fail" and "7777" in json.dumps(rows(damaged))


# -- the CRC-32 of the whole file ----------------------------------------------------------------------------------------------


def test_it_is_recognised_only_where_it_fits(image):
    assert FirmwareImage.parse(image).whole_file_crc and not FirmwareImage.parse(synthetic.build_image()).whole_file_crc
    assert not FirmwareImage.parse(synthetic.build_image(tail=0)).whole_file_crc  # there it is the trailer CRC-32 itself
    own = bytearray(synthetic.build_image())
    at = layout.scan(bytes(own)).trailer_at
    own[-10], own[-1] = 1, 7
    assert trailer.whole_file(bytes(own), at, ()) is None  # the last four bytes are something else
    own[-4:] = crc32_boot(bytes(own[:-4])).to_bytes(4, "big")
    assert trailer.whole_file(bytes(own), at, ()) == len(own) - 4


def test_it_is_shown_and_a_stale_one_is_a_warning_that_fixcrc_mends(tmp_path, image, path):
    states = {c["id"]: c["state"] for c in report("trust-map", path)["data"]["checks"]}
    assert states["trailer-crc32"] == "not-used" and states["whole-file-crc32"] == "ok"
    assert "CRC-32 of the whole file" in run("list", path) and "whole-file" in run("map", path)
    good = next(f for f in report("check", path, code=1)["findings"] if f["code"] == "whole-file-crc32")
    assert good["severity"] == "ok" and "not a signature" in good["message"] and "Who checks it is unknown" in good["message"]
    b = bytearray(image)
    b[-1] ^= 1
    bad = tmp_path / "stale.bin"
    bad.write_bytes(b)
    assert any(f["code"] == "whole-file-crc32" and f["severity"] == "warn" for f in report("check", bad, code=1)["findings"])
    run("fixcrc", bad, "--out", tmp_path / "mended.bin")
    assert (tmp_path / "mended.bin").read_bytes() == image


def test_preflight_leaves_out_the_checksum_only(tmp_path, image, path, font):
    out = tmp_path / "new.bin"
    run("replace", path, "--part", "0110", "--content", font, "--out", out)

    def signature():
        doc = report("preflight", out, "--reference", path, code=1)["data"]  # this small file's 0110 shares a sector with the trailer
        assert "never flash" in doc["emulator_only"]
        return next(c for c in doc["checks"] if c["id"] == "signature")["status"]

    assert signature() == "PASS"
    b = bytearray(out.read_bytes())
    b[-20] ^= 1  # inside 0881
    out.write_bytes(close(b))
    assert signature() == "FAIL"


def test_a_good_verdict_says_that_it_is_no_leave_to_write(listed):
    rep = Report("preflight", "t", result="result: GO")
    emulator_only.mark(rep, listed, b"changed")
    assert rep.result == "result: GO (for the emulator only, never flash)"


# -- every command that writes such a file --------------------------------------------------------------------------------------


def by_replace(tmp, path, font):
    return ["replace", path, "--part", "0110", "--content", font, "--out", tmp / "new.bin"]


def by_pack(tmp, path, font):
    run("unpack", path, tmp / "x")
    assert "never flash" in json.loads((tmp / "x/manifest.json").read_text())["emulator_only"]
    (tmp / "x/parts/0110.bin").write_bytes(font.read_bytes())
    return ["pack", tmp / "x", tmp / "new.bin"]


def by_patch(tmp, path, font):
    run(*by_replace(tmp, path, font))
    (tmp / "new.bin").rename(tmp / "other.bin")
    run("patch", "diff", path, tmp / "other.bin", "--toml", tmp / "p.toml")
    run("patch", "check", tmp / "p.toml", path, code=1)
    return ["patch", "apply", tmp / "p.toml", path, "--to", tmp / "new.bin"]


def by_strings_import(tmp, path, font):
    run("strings", "export", path, "--format", "csv", "--out", tmp / "texts.csv")
    head, *rows = list(csv.reader((tmp / "texts.csv").read_text(encoding="utf-8").splitlines()))
    row = next(r for r in rows if r[1])
    row[1] = row[1][:-1] + row[1][0]
    with (tmp / "new.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([head, row])
    return ["strings", "import", path, tmp / "new.csv", "--out-image", tmp / "new.bin"]


def by_fixcrc(tmp, path, font):
    run(*by_replace(tmp, path, font))
    b = bytearray((tmp / "new.bin").read_bytes())
    b[-1] ^= 1
    (tmp / "stale.bin").write_bytes(b)
    return ["fixcrc", tmp / "stale.bin", "--out", tmp / "new2.bin"]


@pytest.mark.parametrize("how", [by_replace, by_pack, by_patch, by_strings_import, by_fixcrc])
@pytest.mark.parametrize("as_json", [False, True])
def test_a_changed_file_fits_and_is_marked_outside_the_file(tmp_path, image, path, font, how, as_json):
    args = how(tmp_path, path, font)
    # by patch: this small file's 0110 shares a sector with the trailer, which preflight reports
    text = run(*args, *(["--json"] if as_json else []), code=how is by_patch)
    new = args[-1].read_bytes()
    fits(new, image)
    assert "for the emulator only, never flash" in text and "Dell UP3218K" in text and b"never flash" not in new
    if as_json:
        doc = json.loads(text)
        assert "never flash" in doc.get("data", doc)["emulator_only"]


def test_an_unchanged_copy_and_a_monitor_with_a_write_policy_get_no_mark(tmp_path, listed, monkeypatch):
    assert emulator_only.mark_dict({}, listed, listed) == {}
    assert emulator_only.mark_dict({}, listed, b"x")
    monkeypatch.setattr(emulator_only, "family_of", lambda _d: "dell-up2718q")
    assert emulator_only.note(listed) is None


def test_every_other_monitor_without_a_write_policy_is_marked_too(listed, monkeypatch):
    for name in set(flashplan.profiles()) - {"dell-up2718q"}:
        monkeypatch.setattr(emulator_only, "family_of", lambda _d, name=name: name)
        assert "never flash" in emulator_only.note(listed)
    monkeypatch.setattr(emulator_only, "family_of", lambda _d: None)
    assert "this monitor" in emulator_only.note(listed)


def test_there_is_no_flash_plan(tmp_path, path, font):
    run(*by_replace(tmp_path, path, font))
    text = run("flash-plan", path, tmp_path / "new.bin")
    assert "There is no flash plan for the Dell UP3218K" in text and "erases" not in text


# -- the records ---------------------------------------------------------------------------------------------------------------


def test_the_loader_routine_is_the_only_closed_place_of_the_up3218k_program():
    want = {"M2T204": (0x2856F6, 0x285859), "M2T102": (0x284B07, 0x284C6A)}
    for im in protected.load(MONITOR).images:
        (r,) = [r for r in im.ranges if r.space in protected.APP_SPACES]
        assert (r.start, r.end) == next(v for k, v in want.items() if k in im.name) and r.classification.state == "protected"
        (area,) = leftout.application(b"", 0x200000, im.sha256)
        assert area.grade == leftout.COPY and area.start == r.start - protected.APP_BASE
    assert not [r for r in protected.load(MONITOR).family_ranges if r.space in protected.APP_SPACES]


def test_a_key_window_that_only_the_detector_placed_is_a_precaution():
    for im in protected.load(MONITOR).images:
        held = bootareas.closed(im.prefix, list(im.ranges))
        assert len(held) == 2 and not any(c.certain for c in held)
        for r in im.ranges:
            if r.id.startswith("pm-bank"):
                assert r.raw["discovered_start"] in r.reason and "0x251a" not in r.reason


def test_both_versions_of_the_s718ql_leave_out_the_same():
    old, new = protected.load("dell-s718ql").images
    assert new.sha256 == "f5d3d10947049f970ce98cb253667dd9f312397d8efa186b41013e46b4ce48c4"
    for im in (old, new):
        assert [(r.id, r.end - r.start, r.tag, r.classification.state) for r in im.ranges] == [
            ("0107", 0x10008, "[I]", "protected"), ("pm-code-span-unresolved", 0x95C0, "[U]", "protected")]
        assert bootareas.closed(im.prefix, list(im.ranges))[0].start == 0
    assert new.ranges[0].start == 0xAD088 and old.ranges[1].start == new.ranges[1].start == 0x10100


# -- another version of a listed monitor -----------------------------------------------------------------------------------------


@pytest.fixture
def boot_marks():
    data = bytearray(synthetic.build_image())
    data[0x10180:0x101A0] = b"SDCC in-the-standby-program".ljust(32, b"\0")
    data[0x101A0:0x101B0] = b"Jan 12 2019".ljust(16, b"\0")
    return bytes(data)


def other_version(monkeypatch, data, ids=None):
    ids = frozenset(e.ident for e in layout.scan(data).entries) if ids is None else ids
    doc = protected.FamilyData(MONITOR, (), "", (), (), (), partition_tables=((0x32080, ids),))
    monkeypatch.setattr(protected_layout, "layout_docs", lambda: (doc,))


def standby(data):
    text = b"in-the-standby-program"
    boot = dict(toolchain.regions(data)[0])["boot-and-pm"]
    return text in boot, [a for a in toolchain.regions(data)[2] if "other versions of this monitor" in a.what]


def test_another_version_of_a_listed_monitor_keeps_its_standby_program_closed(monkeypatch, boot_marks):
    other_version(monkeypatch, boot_marks)
    seen, areas = standby(boot_marks)
    assert not seen and [(a.start, a.end) for a in areas] == [(0x10080, 0x20080), (0x20080, 0x30080)]
    assert all(a.grade == leftout.CAUTION for a in areas)
    assert "Jan 12 2019" not in str(components.gather(boot_marks))


def test_an_unknown_monitor_is_read_as_before(monkeypatch, boot_marks):
    other_version(monkeypatch, boot_marks, frozenset({0x109, 0xD000}))
    assert standby(boot_marks) == (True, []) and "Jan 12 2019" in str(components.gather(boot_marks))


def test_the_tables_are_those_of_listed_files():
    for d in protected.load_all():
        tables = {im.table for im in d.images}
        assert all(t in tables and 0xD000 in ids for t, ids in d.partition_tables), d.family
    assert {d.family for d in protected.load_all() if not d.partition_tables} == {"dell-xps2720", "lg-27gl850"}


def test_0881_is_open_for_reading_only(image):
    view = FirmwareImage.view_of(image)
    assert 0x881 in {p.ident for p in view.loose} and access.image_access(image).basis == "rule"
    with pytest.raises(Exception, match="no partition 0881"):
        edit.replace_partition(FirmwareImage.parse(image), 0x881, b"x")
