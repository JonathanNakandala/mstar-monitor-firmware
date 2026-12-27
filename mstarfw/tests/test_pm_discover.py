"""Discovery of key-shaped regions and the masking it drives. No real key byte appears here: fixtures use random FAKE keys, assertions use range arithmetic,
and failure messages carry offsets and counts only."""

import json
import random

import pytest
from typer.testing import CliRunner

from imagelib import real_image_paths
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.image import fixcrc, identify, pmcode, pmdiscover

runner = CliRunner()


def _fail(msg):
    pytest.fail(msg, pytrace=False)


def _image(banks: dict[int, list[tuple[int, bytes]]]) -> bytes:
    """Synthetic image with two PM banks of code-like bytes (few distinct values) plus the given fake blobs: {bank: [(offset, blob)]}."""
    buf = bytearray(synthetic.build_image())
    for n, base in enumerate((0x10080, 0x20080)):
        rnd = random.Random(300 + n)
        alphabet = [rnd.randrange(256) for _ in range(24)]
        code = bytearray(rnd.choice(alphabet) for _ in range(0x6000))
        code[0:3] = b"\x02\x29\xb8"
        for off, blob in banks.get(n, []):
            code[off:off + len(blob)] = blob
        buf[base:base + 0xFF80] = bytes(code) + b"\xff" * (0xFF80 - len(code))
    return fixcrc.fix(bytes(buf)).data


def _fake(n: int, seed: int, ksv: bool = False) -> bytes:
    rnd = random.Random(seed)
    b = bytearray(rnd.sample(range(256), 200) + [rnd.randrange(256) for _ in range(max(0, n - 200))])[:n]
    while ksv:
        b[:5] = bytes(rnd.randrange(256) for _ in range(5))
        if sum(bin(x).count("1") for x in b[:5]) == 20:
            break
    return bytes(b)


def _covers(masks, off, ln):
    return any(o <= off and off + ln <= o + n for o, n, _ in masks)


def test_unknown_blob_at_unusual_offset_is_found_and_masked():
    blob = _fake(250, 1)
    img = _image({0: [(0x4A13, blob)]})
    b0, b1 = pmcode.banks(img)
    assert _covers(b0.masks, 0x4A13, 250) and len(b0.findings) == 1 and b0.findings[0].confidence == "[U]"
    assert not b1.findings and [m[:2] for m in b1.masks] == [m[:2] for m in b0.masks]  # a key mask found in one bank is carried to the other
    ext = b0.findings[0]
    assert ext.length - 250 < 2 * pmdiscover.W  # the superset stays near the blob (offsets only)


def test_blob_in_both_banks_with_pointer_and_ksv_header_is_confident():
    blob = _fake(289, 2, ksv=True)
    img0 = bytearray(_image({0: [(0x3000, blob)], 1: [(0x3000, blob)]}))
    base = 0x10080 + 0x1000  # a pointer to the blob start built from two immediate loads, in bank 0 code
    img0[base:base + 6] = bytes([0x75, 0x43, 0x30, 0x75, 0x44, 0x00])
    img = fixcrc.fix(bytes(img0)).data
    b0, b1 = pmcode.banks(img)
    f0, f1 = b0.findings[0], b1.findings[0]
    assert f0.anchor == 0x3000 and f0.mirrored and f1.mirrored and f0.confidence == "[C]" and f1.confidence == "[C]"
    assert _covers(b0.masks, 0x3000, 289) and _covers(b1.masks, 0x3000, 289)


def test_extract_never_writes_a_discovered_blob(tmp_path):
    blob = _fake(300, 3)
    img = _image({1: [(0x5100, blob)]})
    src = tmp_path / "x.bin"
    src.write_bytes(img)
    r = runner.invoke(app, ["pm", "extract", str(src), str(tmp_path / "e")])
    assert r.exit_code == 0, r.stdout  # no acknowledgement needed: the bank-1 finding is carried to bank 0 as a mask
    out = (tmp_path / "e" / "pm_bank1.bin").read_bytes()
    for i in range(0, 300 - 32, 16):
        if out.find(blob[i:i + 32]) >= 0:
            _fail(f"a 32-byte piece of the fake blob (piece offset {i}) is in the extracted bank")
    doc = json.loads((tmp_path / "e" / "pm.json").read_text())
    assert doc["banks"][1]["masked"] and [m["kind"] for m in doc["banks"][0]["masked"]] == ["key"]
    assert "carried from bank 1" in doc["banks"][0]["masked"][0]["label"]
    for k in (blob[:16].hex(), blob[100:116].hex()):
        assert k not in r.stdout and k not in json.dumps(doc)


def test_tables_short_blobs_and_code_are_not_flagged():
    ramp = bytes((i * 3) % 256 for i in range(400))  # smooth lookup table
    short = _fake(40, 5)  # below the detection floor
    img = _image({0: [(0x2000, ramp), (0x3000, short)]})
    assert not pmcode.banks(img)[0].findings


def test_manual_key_range_and_validation(tmp_path):
    img = _image({0: [(0x4000, _fake(280, 4))]})
    src = tmp_path / "m.bin"
    src.write_bytes(img)
    bs = pmcode.banks(img, ((0x1234, 40),))
    assert all(_covers(b.masks, 0x1234, 40) for b in bs)
    r = runner.invoke(app, ["pm", "extract", str(src), str(tmp_path / "e"), "--key-range", "0x1234:40"])
    assert r.exit_code == 0, r.stdout
    doc = json.loads((tmp_path / "e" / "pm.json").read_text())
    assert doc["manual_ranges"] == [{"offset": 0x1234, "length": 40}]
    assert (tmp_path / "e" / "pm_bank0.bin").read_bytes()[0x1234:0x1234 + 40] == bytes(40)
    for bad in ("12", "a:b", "0:0", "65500:100"):
        r = runner.invoke(app, ["pm", "extract", str(src), str(tmp_path / "bad"), "--key-range", bad])
        assert r.exit_code == 3 and "--key-range" in r.stdout + r.stderr


def test_repack_refuses_a_sidecar_that_misses_a_discovered_region(tmp_path):
    img = _image({0: [(0x4000, _fake(280, 6))], 1: [(0x4000, _fake(280, 6))]})
    src = tmp_path / "x.bin"
    src.write_bytes(img)
    assert runner.invoke(app, ["pm", "extract", str(src), str(tmp_path / "e")]).exit_code == 0
    p = tmp_path / "e" / "pm.json"
    doc = json.loads(p.read_text())
    doc["banks"][0]["masked"] = []
    p.write_text(json.dumps(doc))
    with pytest.raises(RefusedError, match="does not mask"):
        pmcode.check_covered(img, doc)
    r = runner.invoke(app, ["pm", "repack", str(tmp_path / "e"), str(tmp_path / "o.bin"), "--base", str(src)])
    assert r.exit_code == 3 and not (tmp_path / "o.bin").exists()


def test_repack_refuses_an_old_unmasked_extract(tmp_path):
    """A pm.json written by an older version for a bank whose key area was not known."""
    img = _image({0: [(0x4000, _fake(280, 6))]})
    doc, _ = pmcode.sidecar(img, pmcode.banks(img), "x.bin")
    with pytest.raises(RefusedError, match="not known"):
        pmcode.check_covered(_image({}), doc)


# ---- real images -----------------------------------------------------------------------------------------------------

EXPECT = {"dell": [(0x2528, 289), (0x2528, 289)], "lg": [(0x24E5, 289), (0x24E5, 289)], "ktc": [(0x163, 289), None], "gp27u": [(0x163, 289), None]}
CARRIED = {"ktc": [(0x163, 289)], "gp27u": [(0x163, 289)]}  # bank 0's key mask is carried to bank 1 (no finding there)


def _real():
    return sorted(k for k, v in real_image_paths().items() if v is not None)


@pytest.mark.needs_dump
@pytest.mark.parametrize("label", _real())
def test_real_image_discovery_and_exact_masks(label):
    path = real_image_paths()[label]
    if path.read_bytes().startswith(identify.LFS_PREFIX):
        pytest.skip("LFS pointer")
    bs = pmcode.banks(identify.read_firmware(path))
    want = EXPECT.get(label, [None, None])
    for b, w in zip(bs, want):
        if w is None:
            assert not b.findings and [m[:2] for m in b.masks] == CARRIED.get(label, []), f"{label} bank {b.index}: unexpected finding or mask"
        else:
            assert len(b.findings) == 1 and b.findings[0].ksv_at, f"{label} bank {b.index}: expected one KSV-headed region"
            assert [m[:2] for m in b.masks] == [w], f"{label} bank {b.index}: mask is not the exact cached range"
            assert _covers(b.masks, w[0], w[1]) and b.findings[0].offset <= w[0] and w[0] + w[1] <= b.findings[0].offset + b.findings[0].length
