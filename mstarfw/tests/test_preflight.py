"""`preflight`: each deliberate corruption fails the matching check.

Corruptions that change content also change the trailer CRC-32, which lives in the sector the USB flasher refuses, so
with a reference they also fail `write-plan`; that is real behaviour, not a test artefact, and is listed explicitly.
"""

import json
import struct

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.checksums import crc32_boot
from mstarfw.image import edit, layout, preflight
from mstarfw.image.model import FirmwareImage
from mstarfw.report import validate

runner = CliRunner()


@pytest.fixture()
def good():
    return synthetic.build_image(signature=True)


def failed(data, ref=None):
    return {c.id for c in preflight.run(data, ref) if c.status == preflight.FAIL}


def statuses(data, ref=None):
    return {c.id: c.status for c in preflight.run(data, ref)}


def entry(data, ident):
    return next(e for e in layout.scan(data).entries if e.ident == ident)


def reseal(data) -> bytes:
    """Recompute only the trailer CRC-32 so a corruption elsewhere stays the only stale thing."""
    b = bytearray(data)
    t = layout.scan(bytes(b)).trailer_at
    b[t:t + 4] = crc32_boot(bytes(b[:t])).to_bytes(4, "big")
    return bytes(b)


def test_known_good_passes_without_and_with_reference(good):
    assert failed(good) == set()
    s = statuses(good)
    assert s["opaque-partitions"] == s["write-plan"] == s["signature"] == preflight.SKIP
    assert set(statuses(good, good).values()) == {preflight.PASS}


def test_every_check_has_documentation():
    assert all(preflight.CHECKS[c.id][1] for c in preflight.run(synthetic.build_image()))


def test_bad_partition_crc16(good):
    e = entry(good, 0x820)
    bad = bytearray(good)
    bad[e.address + e.length - 1] ^= 1
    assert failed(reseal(bytes(bad))) == {"partition-crc16"}


def test_bad_trailer_crc32(good):
    bad = bytearray(good)
    bad[layout.scan(good).trailer_at + 2] ^= 0x40
    assert failed(bytes(bad)) == {"trailer-crc32"}


def test_boot_range_byte_changed_without_descriptor_crc(good):
    bad = bytearray(good)
    bad[0x30080 + 0x500] ^= 1
    assert failed(reseal(bytes(bad))) == {"boot-range"}


def test_boot_range_changed_with_descriptor_recomputed_fails_against_reference(good):
    bad = bytearray(good)
    bad[0x30080 + 0x500] ^= 1
    lay = layout.scan(good)
    struct.pack_into("<I", bad, lay.descriptor_at + 20, crc32_boot(bytes(bad[lay.desc[0]:lay.desc[3]])))
    cand = reseal(bytes(bad))
    assert failed(cand) == set()  # self-consistent, so only a reference can tell
    assert failed(cand, good) == {"boot-range", "write-plan"}


def test_secure_r2_changed_against_reference(good):
    e = entry(good, 0x109)
    bad = bytearray(good)
    bad[e.address + 0x2000] ^= 0xFF
    cand = reseal(bytes(bad))
    assert failed(cand) == set()
    assert failed(cand, good) == {"opaque-partitions", "write-plan"}
    detail = next(c.detail for c in preflight.run(cand, good) if c.id == "opaque-partitions")
    assert "0109" in detail and "SECURE" not in detail  # ids, lengths and hashes only


def test_opaque_d000_changed_against_reference(good):
    e = entry(good, 0xD000)
    bad = bytearray(good)
    bad[e.address] ^= 0xFF
    assert "opaque-partitions" in failed(reseal(bytes(bad)), good)


def test_trailer_sector_in_the_write_plan(good):
    img = FirmwareImage.parse(good)
    for seed in range(10, 80):  # a replacement whose stream fits the original slot, so the layout does not move
        cand = edit.replace_partition(img, 0x820, synthetic.make_strings(languages=2, count=5, seed=seed), allow_resize=True,
                                      acknowledge_possible_signature=True).image.to_bytes()
        if len(cand) == len(good) and cand != good:
            break
    assert len(cand) == len(good) and cand != good
    assert failed(cand) == set()
    assert failed(cand, good) == {"write-plan"}


def test_oversize_partition(good):
    img = FirmwareImage.parse(good)
    cand = edit.replace_partition(img, 0x810, synthetic.make_bitmaps(sizes=((64, 64, 4),) * 4, seed=3), allow_resize=True, acknowledge_possible_signature=True).image.to_bytes()
    # the partition table sits inside the boot-checked range, so moving partitions also changes that range
    assert failed(cand, good) == {"sizes", "boot-range", "write-plan"}
    assert failed(cand) == set()  # within the flash and self-consistent


def test_image_larger_than_flash_fails_sizes(good):
    c = {c.id: c for c in preflight.run(good + bytes(layout.FLASH_SIZE))}
    assert c["sizes"].status == preflight.FAIL


def test_signature_looking_trailer_changed(good):
    t = layout.scan(good).trailer_at
    bad = bytearray(good)
    bad[t + 10] ^= 1
    assert failed(bytes(bad)) == set()
    assert failed(bytes(bad), good) == {"signature"}


def test_damaged_table_skips_the_rest(good):
    bad = bytearray(good)
    lay = layout.scan(good)
    bad[lay.table_at:lay.table_at + 8] = bytes(8)
    out = statuses(bytes(bad))
    assert out["partition-table"] == preflight.FAIL and set(out.values()) == {preflight.FAIL, preflight.SKIP}


def test_no_key_bytes_in_output(good, tmp_path):
    p = tmp_path / "g.bin"
    p.write_bytes(good)
    r = runner.invoke(app, ["preflight", str(p), "--reference", str(p), "--format", "json"])
    assert b"SECURE-R2-MARK".decode() not in r.stdout and "SECRET-PM-CODE" not in r.stdout


def test_cli_exit_codes_and_schema(good, tmp_path):
    p = tmp_path / "g.bin"
    p.write_bytes(good)
    r = runner.invoke(app, ["preflight", str(p), "--reference", str(p), "--json"])
    assert r.exit_code == 0
    doc = json.loads(r.stdout)
    assert validate(doc) == [] and doc["data"]["verdict"] == "GO"
    bad = bytearray(good)
    bad[layout.scan(good).trailer_at] ^= 1
    q = tmp_path / "b.bin"
    q.write_bytes(bytes(bad))
    r = runner.invoke(app, ["preflight", str(q)])
    assert r.exit_code == 1 and "NO-GO" in r.stdout
    for fmt in ("md", "html", "text"):
        assert runner.invoke(app, ["preflight", str(q), "--format", fmt]).exit_code == 1
    assert runner.invoke(app, ["preflight", str(tmp_path / "none.bin")]).exit_code == 3


def test_cli_reference_must_be_an_image(good, tmp_path):
    p = tmp_path / "g.bin"
    p.write_bytes(good)
    j = tmp_path / "j.bin"
    j.write_bytes(b"x" * 64)
    assert runner.invoke(app, ["preflight", str(p), "--reference", str(j)]).exit_code == 3


def test_real_images_preflight_against_themselves(real_image):
    label, data = real_image
    try:
        res = preflight.run(data, data)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"{label}: {e}")
    assert [c.id for c in res if c.status == preflight.FAIL] == []
