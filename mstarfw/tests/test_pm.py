"""`pm` info/extract/repack/diff. The key range is never printed: every failure message below shows offsets and counts only."""

import hashlib
import json
import random

import pytest
from typer.testing import CliRunner

from imagelib import real_image_paths
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.image import fixcrc, identify, pmcode

runner = CliRunner()
KEY_AT, KEY_LEN = 0x2528, 289


def _fake_key(seed=5) -> bytes:
    """NOT a real key: random bytes shaped like one (20-bit header, many distinct values) so the detector fires on a synthetic image."""
    rnd = random.Random(seed)
    while True:
        hdr = bytes(rnd.randrange(256) for _ in range(5))
        if sum(bin(x).count("1") for x in hdr) == 20:
            break
    return hdr + bytes(rnd.sample(range(256), 200)[:200]) + bytes(rnd.randrange(256) for _ in range(84))


def _pm_image(with_key=True) -> tuple[bytes, list[bytes]]:
    """Synthetic image with two PM banks of fake code (+ fake key at 0x2528 when asked); trailer CRC repaired. Returns (image, [key per bank]).
    Bank 1 equals bank 0 in 0x0000..0x2fff (the mirror) and differs in 0x3000..0x3fff."""
    buf = bytearray(synthetic.build_image())
    keys = []
    for n, base in enumerate((0x10080, 0x20080)):
        rnd = random.Random(100)
        # code-like: few distinct values, so only the fake key looks random; none of them is a jump, call or return, so only the one planted RET is reachable
        alphabet = [v for v in (rnd.randrange(256) for _ in range(80)) if v & 0x1F != 1 and v not in (0x02, 0x12, 0x22, 0x32, 0x73, 0x80)][:24]
        code = bytearray(rnd.choice(alphabet) for _ in range(0x3000))  # common region: the same in both banks (the mirror test), key masks aside
        rnd = random.Random(200 + n)
        code += bytes(rnd.choice(alphabet) for _ in range(0x1000))  # banked region: bank-specific
        code[0:3] = b"\x02\x29\xb8"
        code[0x29B8] = 0x22
        key = _fake_key(7 + n)
        keys.append(key)
        if with_key:
            code[KEY_AT:KEY_AT + KEY_LEN] = key
        buf[base:base + 0xFF80] = bytes(code) + b"\xff" * (0xFF80 - len(code))
    return fixcrc.fix(bytes(buf)).data, keys


def _fail(msg):
    pytest.fail(msg, pytrace=False)


def _find_window(hay: bytes, win: bytes, what: str):
    i = hay.find(win)
    if i >= 0:
        _fail(f"{what}: a {len(win)}-byte key window appears at offset {i:#x}")


def test_masks_are_ranges_only():
    img, _ = _pm_image()
    bs = pmcode.banks(img)
    assert [b.index for b in bs] == [0, 1] and all(b.masks == ((KEY_AT, KEY_LEN, bs[0].masks[0][2]),) for b in bs)
    assert pmcode.spans(bs[0].masks, pmcode.WINDOW) == [(0, KEY_AT), (KEY_AT + KEY_LEN, pmcode.WINDOW)]


def test_extract_masks_exactly_the_range_and_nothing_else():
    img, keys = _pm_image()
    bs = pmcode.banks(img)
    doc, files = pmcode.sidecar(img, bs, "x.bin")
    for b, it in zip(bs, doc["banks"]):
        out, base = files[it["file"]], it["flash_start"]
        assert len(out) == pmcode.WINDOW
        if out[KEY_AT:KEY_AT + KEY_LEN] != bytes(KEY_LEN):
            _fail("masked range is not all fill")
        for s, e in pmcode.spans(b.all_masks, pmcode.WINDOW):  # outside every mask the output is the original
            if out[s:e] != img[base + s:base + e]:
                _fail(f"bank {b.index}: bytes outside the masks differ from the original in [{s:#x}, {e:#x})")
        _find_window(out, keys[b.index], f"bank {b.index}")
        _find_window(out, keys[b.index][:32], f"bank {b.index} (32-byte prefix)")
    assert [m["kind"] for m in doc["banks"][0]["masked"]] == ["key"]  # bank 0: the key mask only
    assert doc["banks"][1]["bank_policy"]["mirror"]["verdict"] == "mirrored" and doc["banks"][1]["bank_policy"]["withheld_bytes"] > 0
    assert doc["family"] and doc["key_range_known"] and doc["fill_byte"] == 0
    assert all(len(k) == 289 for k in keys) and "discovery" in doc["banks"][0]


def test_roundtrip_no_edit_is_identical_and_edit_lands_only_outside_mask():
    img, keys = _pm_image()
    doc, files = pmcode.sidecar(img, pmcode.banks(img), "x.bin")
    assert pmcode.splice(img, doc, {0: files["pm_bank0.bin"], 1: files["pm_bank1.bin"]}).data == img
    ed = bytearray(files["pm_bank1.bin"])
    ed[0x100], ed[0x101], ed[0x2F00] = 0xAA, 0xBB, 0xCC
    sp = pmcode.splice(img, doc, {1: bytes(ed)})
    assert sp.changed == [{"bank": 1, "runs": [(0x100, 2), (0x2F00, 1)], "bytes": 3}]
    out = sp.data
    assert out[0x20080 + 0x100:0x20080 + 0x102] == b"\xaa\xbb"
    diffs = [i for i in range(len(img)) if img[i] != out[i]]
    assert diffs == [0x20180, 0x20181, 0x20080 + 0x2F00]
    assert out[0x20080 + KEY_AT:0x20080 + KEY_AT + KEY_LEN] == keys[1]  # still in place (compared, never shown)
    ed2 = bytearray(files["pm_bank1.bin"])
    ed2[0x3100] = 0x55  # a withheld bank-1 span: the edit is refused, offsets only
    with pytest.raises(RefusedError, match="masked range"):
        pmcode.splice(img, doc, {1: bytes(ed2)})


def test_edit_inside_a_masked_range_is_refused_with_offsets_only():
    img, keys = _pm_image()
    doc, files = pmcode.sidecar(img, pmcode.banks(img), "x.bin")
    ed = bytearray(files["pm_bank0.bin"])
    ed[KEY_AT + 10] = 0x77
    with pytest.raises(RefusedError) as e:
        pmcode.splice(img, doc, {0: bytes(ed)})
    msg = str(e.value)
    assert "masked range" in msg and "0x2532" in msg and f"{0x77:02x}" not in msg.replace("0x2532", "")
    for k in keys:
        assert k[:8].hex() not in msg


def test_wrong_base_and_wrong_size_are_refused():
    img, _ = _pm_image()
    doc, files = pmcode.sidecar(img, pmcode.banks(img), "x.bin")
    with pytest.raises(RefusedError):
        pmcode.splice(img[:-1] + b"\x01", doc, {0: files["pm_bank0.bin"]})
    with pytest.raises(RefusedError):
        pmcode.splice(img, doc, {0: files["pm_bank0.bin"][:-1]})


def test_a_bank_with_no_known_key_area_is_never_written():
    img, _ = _pm_image(with_key=False)
    bs = pmcode.banks(img)
    assert all(not b.masks for b in bs) and pmcode.family(bs) is None
    with pytest.raises(RefusedError, match="key area of this standby program is not known"):
        pmcode.sidecar(img, bs, "x.bin")
    given = pmcode.banks(img, ((0x1234, 40),))  # a range from the user is masked too, but it does not prove where the key is
    assert all(b.masks and not pmcode.key_masked(b) for b in given)
    with pytest.raises(RefusedError, match="not known"):
        pmcode.sidecar(img, given, "x.bin")


def test_diff_ignores_masked_ranges():
    a, _ = _pm_image()
    b = bytearray(a)
    b[0x10080 + KEY_AT + 3] ^= 0xFF  # key differs
    b[0x10080 + 0x500] ^= 0x01
    res = pmcode.diff(a, bytes(b))
    assert res[0]["runs"] == [(0x500, 1)] and res[0]["masked"][0]["equal"] is False and res[1]["bytes"] == 0 and res[1]["masked"][0]["equal"] is True


# ---- CLI -------------------------------------------------------------------------------------------------------------

def _cli(*a):
    r = runner.invoke(app, [str(x) for x in a])
    return r.exit_code, r.stdout + r.stderr


def test_cli_extract_repack_edit_and_loud_warning(tmp_path):
    img, keys = _pm_image()
    src = tmp_path / "pm.bin"
    src.write_bytes(img)
    d = tmp_path / "x"
    code, out = _cli("pm", "extract", src, d)
    assert code == 0, out
    assert sorted(p.name for p in d.iterdir()) == ["pm.json", "pm_bank0.bin", "pm_bank1.bin"]
    doc = json.loads((d / "pm.json").read_text())
    blank = sum(b["key_masked_bytes"] + (b["bank_policy"] or {"withheld_bytes": 0})["withheld_bytes"] for b in doc["banks"])
    assert blank > 2 * KEY_LEN and f"not for running: {blank} byte(s) are blanked" in " ".join(out.split()) and "everything else runs" not in out
    for p in d.iterdir():
        for k in keys:
            _find_window(p.read_bytes(), k[:32], p.name)
    assert _cli("pm", "extract", src, d)[0] == 3  # never overwrites
    r0 = tmp_path / "same.bin"
    assert _cli("pm", "repack", d, r0, "--base", src)[0] == 0 and r0.read_bytes() == img
    ed = bytearray((d / "pm_bank0.bin").read_bytes())
    ed[0x40] ^= 0x10
    (d / "pm_bank0.bin").write_bytes(bytes(ed))
    r1 = tmp_path / "edit.bin"
    code, out = _cli("pm", "repack", d, r1, "--base", src, "--no-color")
    assert code == 1, out  # exit 1: the programmer warning is a finding
    assert "external SPI programmer" in out and "CANNOT go through the USB flasher" in out and "trailer CRC-32" in out
    new = r1.read_bytes()
    assert fixcrc.stale(new) == [] and new != img and sum(x != y for x, y in zip(new, img)) >= 1
    assert _cli("pm", "repack", d, r1, "--base", src)[0] == 3  # exists
    for k in keys:
        assert k[:8].hex() not in out
    ed[KEY_AT] = 1
    (d / "pm_bank0.bin").write_bytes(bytes(ed))
    code, out = _cli("pm", "repack", d, tmp_path / "bad.bin", "--base", src)
    assert code == 3 and "masked range" in out and not (tmp_path / "bad.bin").exists()


def test_cli_info_diff_and_refusal_that_no_option_changes(tmp_path):
    img, _ = _pm_image(with_key=False)
    src = tmp_path / "nokey.bin"
    src.write_bytes(img)
    code, out = _cli("pm", "info", src, "--json")
    assert code == 1 and json.loads(out)["data"]["banks"][0]["key_range_known"] is False
    code, out = _cli("pm", "extract", src, tmp_path / "e")
    assert code == 3 and "Nothing was written" in out and "mstarfw extract" in out and not (tmp_path / "e").exists()
    assert _cli("pm", "extract", src, tmp_path / "e", "--key-range", "0x1234:40")[0] == 3 and not (tmp_path / "e").exists()
    assert _cli("pm", "extract", src, tmp_path / "e", "--i-know-no-key-range")[0] == 2 and not (tmp_path / "e").exists()  # the option is gone
    assert _cli("pm", "diff", src, src)[0] in (0, 1)


# ---- real images -----------------------------------------------------------------------------------------------------

def _real():
    return sorted(k for k, v in real_image_paths().items() if v is not None)


@pytest.mark.needs_dump
@pytest.mark.parametrize("label", _real())
def test_real_images_roundtrip_byte_identical(label, tmp_path):
    path = real_image_paths()[label]
    raw = path.read_bytes()
    if raw.startswith(identify.LFS_PREFIX):
        pytest.skip("LFS pointer")
    data = identify.read_firmware(path)
    bs = pmcode.banks(data)
    assert bs, f"{label}: no PM bank"
    if not all(pmcode.key_masked(b) for b in bs):
        with pytest.raises(RefusedError, match="not known"):
            pmcode.sidecar(data, bs, label)
        return
    doc, files = pmcode.sidecar(data, bs, label)
    sp = pmcode.splice(data, doc, {it["bank"]: files[it["file"]] for it in doc["banks"]})
    assert sp.data == data and fixcrc.fix(sp.data).data == data
    for it in doc["banks"]:  # extracted == original outside the masked ranges, fill inside (range arithmetic)
        out, base = files[it["file"]], it["flash_start"]
        masks = [(m["offset"], m["length"]) for m in it["masked"]]
        for s, e in pmcode.spans([(o, n, "") for o, n in masks], pmcode.WINDOW):
            if out[s:e] != data[base + s:base + e]:
                _fail(f"{label} bank {it['bank']}: extracted bytes differ from the original in [{s:#x}, {e:#x})")
        for o, n in masks:
            if out[o:o + n] != bytes(n):
                _fail(f"{label} bank {it['bank']}: masked range {o:#x}+{n} is not all fill")
        for m in it["masked"]:
            if m["kind"] == "key":  # a key range never appears in the output (bank-level spans are spans, not keys: no window search)
                _find_window(out, data[base + m["offset"]:base + m["offset"] + m["length"]], f"{label} bank {it['bank']}")
        assert hashlib.sha256(out).hexdigest()[:12] == it["masked_file_sha12"]


@pytest.mark.needs_dump
def test_dell_masks_and_trailer_math(dell_bytes):
    bs = pmcode.banks(dell_bytes)
    assert [(b.flash_start, b.masks[0][:2]) for b in bs] == [(0x10080, (KEY_AT, KEY_LEN)), (0x20080, (KEY_AT, KEY_LEN))]
    assert all(b.window[1] <= 0x30000 for b in bs)  # below the boot range [0x30080, ...): the boot-range CRC-32 is untouched by a PM edit
