"""`mstarfw trust-map`: synthetic Dell-shaped and HP-shaped images, goldens in tests/golden/trustmap/ (own harness, no registry needed)."""

import json
import random

import pytest
import typer
from typer.testing import CliRunner

from imagelib import DELL
from mstarfw import synthetic
from mstarfw.commands import trustmap as cmd
from mstarfw.core.checksums import crc32_boot
from mstarfw.core.errors import FormatError
from mstarfw.image import layout
from mstarfw.image import trustmap as lib

app = typer.Typer()
cmd.register(app)
runner = CliRunner()


def hp_shaped() -> bytes:
    """A synthetic image with the HP tail shape: 256 filler signature bytes, then 786 bytes ending in a period-5 `mstar` run."""
    rnd = random.Random(11)
    block = bytearray(rnd.randrange(256) for _ in range(lib.HP_KEY_LEN))
    block[-25:] = (b"mstar" * 5)[:25]
    return synthetic.build_image(tail=0) + bytes(rnd.randrange(256) for _ in range(lib.HP_SIG_LEN)) + bytes(block)


def ids(checks):
    return [c.id for c in checks]


def up2718q_named(data: bytes) -> bytes:
    """A copy whose trailer after the CRC-32 names the model, as the Dell's does (synthetic)."""
    at = layout.scan(data).trailer_at + 4
    block = b"UP2718Q\0M2T102\0" b"2017-11-14 15:50\0D15E\0"
    return data[:at] + block + data[at + len(block):]


def test_recognised_up2718q_keeps_its_family_and_an_unrecognised_image_gets_neutral_wording():
    dell = {c.id: c for c in lib.build(up2718q_named(synthetic.build_image())).checks}
    tm = lib.build(synthetic.build_image())
    other = {c.id: c for c in tm.checks}
    assert lib.build(up2718q_named(synthetic.build_image())).family == "dell-up2718q" and tm.family == "mstar-generic"
    assert set(dell) == set(other)  # the machine-readable check names do not change
    assert "Dell" in tm.label and other["updater-sum16"].checker == "unknown"
    assert not any("vendor updater refuses" in c.on_failure for c in other.values())


def test_dell_shaped_lists_every_range_and_all_stored_values_ok():
    data = up2718q_named(synthetic.build_image())
    tm = lib.build(data)
    assert tm.family == "dell-up2718q"
    got = set(ids(tm.checks))
    assert {"pre-boot", "boot-crc32", "trailer-crc32", "updater-sum16", "ecdsa-tail", "d000", "opaque:0109"} <= got
    assert any(i.startswith("partition-crc16:") for i in got)
    stored = [c for c in tm.checks if c.stored is not None]
    assert len(stored) >= 6 and all(c.state == "ok" and c.stored == c.computed for c in stored)
    by = {c.id: c for c in tm.checks}
    assert by["boot-crc32"].checker == "stage 2" and by["boot-crc32"].enforced == "device"
    assert by["trailer-crc32"].enforced == "none" and by["ecdsa-tail"].enforced == "host" and by["ecdsa-tail"].state == "present"
    assert by["updater-sum16"].computed == sum(data) & 0xFFFF


def test_hp_shaped_has_rsa_and_stage_checkers():
    data = hp_shaped()
    tm = lib.build(data)
    assert tm.family == "hp-rsa2048"
    by = {c.id: c for c in tm.checks}
    t = by["trailer-crc32"].stored_at
    assert by["rsa2048-sha256"].ranges == ((0, t + 4),) and by["rsa2048-sha256"].checker == "stage 2" and by["rsa2048-sha256"].state == "present"
    assert by["trailer-crc32"].checker == "stage 1" and by["boot-crc32"].checker == "stage 2"
    assert tm.tail["signature"]["offset"] == t + 4 and tm.tail["signature"]["length"] == 256 and tm.tail["key_block"]["length"] == 786
    assert tm.coverage(("device",)) == [(t + 4, len(data))]
    assert all(c.state == "ok" for c in tm.checks if c.stored is not None)


def test_affected_follows_ranges_and_stored_values():
    tm = lib.build(synthetic.build_image())
    by = {c.id: c for c in tm.checks}
    a = by["boot-crc32"].ranges[0][0]
    assert "boot-crc32" in ids(lib.affected(tm, a + 10, 4))
    assert "boot-crc32" in ids(lib.affected(tm, by["boot-crc32"].stored_at, 1))  # the stored word itself
    pid = next(i for i in by if i.startswith("partition-crc16:"))
    lo, hi = by[pid].ranges[0]
    hit = ids(lib.affected(tm, lo + 1, 1))
    assert pid in hit and "trailer-crc32" in hit and "boot-crc32" not in hit
    assert "boot-crc32" not in ids(lib.affected(tm, 0, 16))  # stage 1/2 area is outside the boot range


def test_stale_boot_crc_is_reported_stale_and_fails(tmp_path):
    data = bytearray(synthetic.build_image())
    tm = lib.build(bytes(data))
    d = next(c for c in tm.checks if c.id == "boot-crc32")
    data[d.ranges[0][0] + 0x2100] ^= 1  # inside the boot range, stored CRC now wrong
    tm2 = lib.build(bytes(data))
    assert next(c for c in tm2.checks if c.id == "boot-crc32").state == "stale"
    p = tmp_path / "bad.bin"
    p.write_bytes(bytes(data))
    assert runner.invoke(app, [str(p), "--no-color"]).exit_code == 1


def test_not_an_image_is_input_error(tmp_path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"\x00" * 4096)
    assert runner.invoke(app, [str(p)]).exit_code == 3
    with pytest.raises(FormatError):
        lib.build(b"\x00" * 4096)


@pytest.mark.parametrize("fmt", ["text", "json", "md", "html"])
def test_formats_and_edit_option(tmp_path, fmt):
    p = tmp_path / "h.bin"
    p.write_bytes(hp_shaped())
    r = runner.invoke(app, [str(p), "--format", fmt, "--edit", "0x40000", "--edit", "0x40000:16", "--no-color"])
    assert r.exit_code == 0, r.output
    assert "rsa2048-sha256" in r.stdout
    if fmt == "json":
        doc = json.loads(r.stdout)
        assert doc["command"] == "trust-map" and doc["data"]["family"] == "hp-rsa2048" and len(doc["data"]["edits"]) == 2
        assert "key_block" in doc["data"]["tail"] and "mstar" not in r.stdout.lower().replace("mstarfw", "")
    assert runner.invoke(app, [str(p), "--edit", "zz"]).exit_code == 2


def test_no_key_bytes_in_output(tmp_path):
    data = hp_shaped()
    p = tmp_path / "h.bin"
    p.write_bytes(data)
    out = runner.invoke(app, [str(p), "--json"]).stdout
    key_hex = data[-lib.HP_KEY_LEN:][:32].hex()
    assert key_hex not in out and data[-lib.HP_KEY_LEN - lib.HP_SIG_LEN:][:32].hex() not in out


def test_trailer_crc_matches_independent_computation():
    data = synthetic.build_image()
    tm = lib.build(data)
    t = next(c for c in tm.checks if c.id == "trailer-crc32")
    assert t.computed == crc32_boot(data[: t.stored_at])


@pytest.mark.golden
def test_golden_trustmap(golden, tmp_path):
    subjects = {"synthetic": synthetic.build_image(), "synthetic-hp": hp_shaped(), "synthetic-dough": synthetic.build_dough_like()}
    if DELL.exists() and golden.ships("trustmap/dell"):
        subjects["dell"] = DELL.read_bytes()
    for label, data in subjects.items():
        p = tmp_path / f"{label}.bin"
        p.write_bytes(data)
        r = runner.invoke(app, [str(p), "--no-color", "--edit", "0x40000"])
        golden.compare(f"trustmap/{label}", f"exit={r.exit_code}\n--stdout--\n{r.stdout}\n--stderr--\n{r.stderr}")
    golden.assert_ok()
