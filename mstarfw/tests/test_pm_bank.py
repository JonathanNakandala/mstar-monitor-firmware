"""Bank-level masking of the PM banks and the sealed mirror test. SYNTHETIC two-bank images only: every 'key' here is random fake data planted
to prove it never reaches an output (stdout, JSON, sidecar, bank files). Assertions use range arithmetic; failure messages carry offsets and counts."""

import json
import random

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import RefusedError
from mstarfw.image import fixcrc, pmbank, pmcode

runner = CliRunner()
THUNKS = 0x0400
STUB = 0x2000
BANKED = 0x3000
T0 = [0x3100, 0x3110, 0x3120, 0x3130]  # bank 0 far-call targets
T1 = [0x3200, 0x3210, 0x3220, 0x32F0]  # bank 1 far-call targets (the four high bytes and one low byte differ: 5 differing offsets)
KEY_A_AT, KEY_B_AT, KEY_C_AT, KEY_D_AT = 0x163, 0x3800, 0x32F2, 0x3900
STAT_WORDS = ("distinct ratio", "distinct_ratio", "ratio", "entropy_bits", "ones fraction", "ones-fraction", "ones_fraction", "peak", "ksv_header_at", "bits per byte")


def _fail(msg):
    pytest.fail(msg, pytrace=False)


def _alpha(rnd):
    """Code-like filler values: none is a jump, call or return, so nothing but the planted code is ever reachable."""
    return [v for v in (rnd.randrange(256) for _ in range(120)) if v & 0x1F != 1 and v not in (0x02, 0x12, 0x22, 0x32, 0x73, 0x80, 0x90, 0xA5, 0xFF)][:24]


def fake_key(n: int, seed: int, ksv: bool = False, distinct: int = 200) -> bytes:
    rnd = random.Random(seed)
    b = bytearray(rnd.sample(range(256), min(distinct, n)) + [rnd.randrange(256) for _ in range(max(0, n - distinct))])[:n]
    while ksv:
        b[:5] = bytes(rnd.randrange(256) for _ in range(5))
        if sum(bin(x).count("1") for x in b[:5]) == 20:
            break
    return bytes(b)


KEYS = {"A": fake_key(289, 11, ksv=True), "C": fake_key(289, 13), "B": fake_key(48, 12, distinct=48), "D": fake_key(48, 14, distinct=48),
        "E": bytes(random.Random(15).choice(range(0xB0, 0xBA)) for _ in range(120))}


def _filler() -> bytes:
    rnd = random.Random(500)
    alpha = _alpha(rnd)
    return bytes(rnd.choice(alpha) for _ in range(BANKED))


def _code(bank: int, *, banked_diverged: bool = False, relocated: bool = False, shared_page: bool = False) -> bytearray:
    code = bytearray(_filler())  # the common region: identical in both banks
    rnd = random.Random(600 + bank)
    alpha2 = _alpha(rnd)
    code += bytes(rnd.choice(alpha2) for _ in range(0x1000))
    code[0:3] = b"\x02\x01\x00"
    for v in pmbank.VECTORS[1:]:
        code[v] = 0x32
    code[0x100] = 0x22
    targets = T1 if bank else T0
    for k, t in enumerate(targets):
        code[THUNKS + 6 * k:THUNKS + 6 * k + 6] = bytes([0x90, t >> 8, t & 0xFF, 0x02, STUB >> 8, STUB & 0xFF])
    code[STUB] = 0x73
    code[KEY_A_AT:KEY_A_AT + 289] = KEYS["A"]  # the shared blob: the same address in both banks (the Dell pattern)
    if bank == 1 and not banked_diverged:
        code[T1[0]:T1[0] + 5] = bytes([0x90, 0x38, 0x00, 0xE0, 0x22])  # a reader: MOV DPTR,#0x3800 ; MOVX A,@DPTR ; RET (names the data at 0x3800)
        for t, imm in zip(T1[1:], (5, 6)):
            code[t:t + 3] = bytes([0x74, imm, 0x22])
        code[T1[3]:T1[3] + 2] = bytes([0x74, 7])  # falls through into a detectable key that no RET separates
        code[KEY_C_AT:KEY_C_AT + 289] = KEYS["C"]
        code[KEY_B_AT:KEY_B_AT + 48] = KEYS["B"]  # a short blob a reader names: the detector does not see it, the reader rule withholds it
        code[KEY_D_AT:KEY_D_AT + 48] = KEYS["D"]  # a short blob nothing names or reaches
    if bank == 1 and relocated:
        code[0x1000:0x1000 + 120] = KEYS["E"]  # key-like data where bank 0 holds code
    if bank == 1 and banked_diverged:
        rnd = random.Random(900)
        code[0x0030:BANKED] = bytes(rnd.choice(alpha2) for _ in range(BANKED - 0x30))
        if shared_page:
            code[0x2800:0x3000] = _filler()[0x2800:0x3000]  # a page both banks carry (a bank-switch trampoline page, say) away from the vectors
    code[-1] = 0x00
    return code


def image(**kw) -> bytes:
    buf = bytearray(synthetic.build_image())
    for n, base in enumerate((0x10080, 0x20080)):
        code = _code(n, **kw)
        buf[base:base + 0xFF80] = bytes(code) + b"\xff" * (0xFF80 - len(code))
    return fixcrc.fix(bytes(buf)).data


def _covers(masks, off, ln):
    return any(m[0] <= off and off + ln <= m[0] + m[1] for m in masks)


def _no_secret(blob: bytes, what: str, names=("A", "B", "C", "D", "E")):
    for k in names:
        key = KEYS[k]
        for i in range(0, len(key) - 16, 8):
            if blob.find(key[i:i + 16]) >= 0:
                _fail(f"{what}: a 16-byte piece of fake key {k} (piece offset {i}) is present")
            if key[i:i + 16].hex().encode() in blob:
                _fail(f"{what}: the hex of a 16-byte piece of fake key {k} (piece offset {i}) is present")


def _run(args, tmp_path):
    r = runner.invoke(app, [str(a) for a in args])
    return r


# ---- the mirror test and the bank-level policy ----------------------------------------------------------------------

def test_mirror_counts_the_thunk_bytes_and_the_verdict_is_mirrored():
    img = image()
    b0, b1 = pmcode.banks(img)
    m = b1.policy.mirror
    assert b0.policy is None and m.verdict == "mirrored", m
    assert m.differing == 5 and BANKED <= m.common_end < BANKED + 0x20 and m.compared > 0x2000, (m.differing, m.common_end)
    assert all(a < BANKED for a, _ in m.runs)
    assert _covers(b1.masks, KEY_A_AT, 289) and _covers(b0.masks, KEY_A_AT, 289)  # the same mask address in both banks


def test_reachable_code_is_released_data_a_reader_names_and_an_unreachable_blob_are_not():
    img = image()
    bs = pmcode.banks(img)
    b1, pol = bs[1], bs[1].policy
    out = pmcode.masked_bank(img, b1)
    orig = img[b1.flash_start:b1.flash_start + pmcode.WINDOW]
    assert pol.stubs == 4 and pol.named >= 1
    # released: the far-call target functions and the reader's own instructions
    assert out[T1[0]:T1[0] + 5] == orig[T1[0]:T1[0] + 5] and out[T1[1]:T1[1] + 3] == orig[T1[1]:T1[1] + 3]
    assert all(any(a <= t and t + n <= b for a, b in pol.allow) for t, n in ((T1[0], 5), (T1[1], 3), (T1[2], 3)))
    # withheld: the blob the reader names, the blob nothing names, the detectable blob that follows a fall-through
    for at, n in ((KEY_B_AT, 48), (KEY_D_AT, 48), (KEY_C_AT, 289)):
        assert out[at:at + n] == bytes(n) and _covers(b1.all_masks, at, n), f"{at:#x}+{n} is not masked"
    assert not any(a < KEY_C_AT + 289 and KEY_C_AT < b for a, b in pol.allow), "reachable set enters the detected key"
    assert not any(a < KEY_B_AT + 512 and KEY_B_AT < b for a, b in pol.allow), "reachable set enters the span a reader names"
    _no_secret(out, "bank 1 released view")
    assert pol.released + sum(n for _, n, _ in pol.withheld) + sum(n for o, n, _ in b1.masks if o < pol.used) >= pol.used


def test_bank_zero_is_released_except_the_key_mask():
    img = image()
    b0 = pmcode.banks(img)[0]
    out = pmcode.masked_bank(img, b0)
    assert b0.withheld == () and b0.all_masks == b0.masks and _covers(b0.masks, KEY_A_AT, 289)
    assert _covers(b0.masks, KEY_C_AT, 289)  # the detectable bank-1 key is carried to bank 0 as a mask (offsets only)
    _no_secret(out, "bank 0 released view")


def test_a_relocated_key_in_the_common_region_makes_the_verdict_partial_and_stays_masked(tmp_path):
    img = image(relocated=True)
    b1 = pmcode.banks(img)[1]
    assert b1.policy.mirror.verdict == "partial" and b1.policy.mirror.differing > pmbank.MIRROR_MAX, b1.policy.mirror
    out = pmcode.masked_bank(img, b1)
    assert out[0x1000:0x1000 + 120] == bytes(120)  # differs from bank 0 and is not reachable: withheld
    _no_secret(out, "bank 1 released view (relocated key)", ("E",))


def test_diverged_banks_release_only_reachable_code():
    img = image(banked_diverged=True)
    b1 = pmcode.banks(img)[1]
    assert b1.policy.mirror.verdict == "diverged" and b1.policy.mirror.common_end < pmbank.MIN_COMMON
    out = pmcode.masked_bank(img, b1)
    orig = img[b1.flash_start:b1.flash_start + pmcode.WINDOW]
    equal_outside = sum(1 for i in range(b1.policy.used) if out[i] and out[i] == orig[i])
    assert equal_outside <= b1.policy.released and b1.policy.released < b1.policy.used // 2


def test_a_shared_page_away_from_the_vectors_is_released_even_when_the_prefix_diverges():
    img = image(banked_diverged=True, shared_page=True)
    b1 = pmcode.banks(img)[1]
    m = b1.policy.mirror
    assert m.verdict == "diverged" and m.agree and m.agree[-1][0] <= 0x2800 and m.agree[-1][1] >= 0x3000, m.agree
    out = pmcode.masked_bank(img, b1)
    orig = img[b1.flash_start:b1.flash_start + pmcode.WINDOW]
    assert out[0x2810:0x2FF0] == orig[0x2810:0x2FF0]


def test_a_lone_bank_one_has_no_mirror():
    m = pmbank.mirror(None, bytes(0x400), (), 0x400)
    assert m.verdict == "no-bank0" and m.differing == 0


def test_the_decoder_lengths_and_flow():
    assert [pmbank.length(o) for o in (0x00, 0x02, 0x12, 0x22, 0x74, 0x75, 0x85, 0x90, 0xB4, 0xD5, 0xDF, 0xE0, 0x73, 0x01, 0x11)] == [1, 3, 3, 1, 2, 3, 3, 3, 3, 3, 2, 1, 1, 2, 2]
    code = bytearray(0x1000)
    code[0x0010:0x0012] = b"\x80\xfe"  # SJMP to itself
    assert pmbank.step(bytes(code), 0x10) == (2, "jump", [0x10])
    code[0x0020:0x0022] = b"\x61\x34"  # AJMP page 3: (0x22 & 0xF800) | 0x300 | 0x34
    assert pmbank.step(bytes(code), 0x20) == (2, "jump", [0x334])
    code[0x0030] = 0xA5
    assert pmbank.step(bytes(code), 0x30) is None
    code[0x0040:0x0043] = b"\xb4\x05\x04"  # CJNE A,#5,+4
    assert pmbank.step(bytes(code), 0x40) == (3, "cond", [0x47])


def test_reachability_stops_at_blocked_bytes_and_at_undecodable_ones():
    code = bytes([0x00, 0x00, 0x00, 0x00, 0xA5, 0x00, 0x22])
    mark, starts = pmbank.reachable(code, [0], bytearray(len(code)), len(code))
    assert list(mark) == [1, 1, 1, 1, 0, 0, 0] and starts == {0, 1, 2, 3}
    blocked = bytearray(len(code))
    blocked[2] = 1
    mark, _ = pmbank.reachable(code, [0], blocked, len(code))
    assert list(mark) == [1, 1, 0, 0, 0, 0, 0]


# ---- outputs: nothing secret, no statistic -----------------------------------------------------------------------------

def _all_outputs(tmp_path):
    img = image()
    src = tmp_path / "x.bin"
    src.write_bytes(img)
    outs = {}
    for name, args in (("info", ["pm", "info", src]), ("info-json", ["pm", "info", src, "--json"]),
                       ("mirror", ["pm", "mirror", src, "--offsets"]),
                       ("mirror-json", ["pm", "mirror", src, "--json", "--offsets"]), ("diff", ["pm", "diff", src, src, "--json"]),
                       ("extract", ["pm", "extract", src, tmp_path / "e"]), ("extract-json", ["pm", "extract", src, tmp_path / "e2", "--json"])):
        r = _run(args, tmp_path)
        assert r.exit_code in (0, 1), (name, r.exit_code)
        outs[name] = (r.stdout + r.stderr).encode()
    for d in ("e", "e2"):
        for f in (tmp_path / d).iterdir():
            outs[f"{d}/{f.name}"] = f.read_bytes()
    return outs


def test_no_command_output_or_file_contains_a_fake_key_or_a_statistic(tmp_path):
    outs = _all_outputs(tmp_path)
    assert len(outs) >= 13
    for name, blob in outs.items():
        _no_secret(blob, name)
        low = blob.lower()
        if name.endswith(".bin"):
            continue
        for w in STAT_WORDS:
            if w.encode() in low:
                _fail(f"{name}: output mentions {w!r} (S2: no statistic over a key-shaped region leaves the tool)")


def test_info_and_sidecar_json_have_no_statistic_fields(tmp_path):
    outs = _all_outputs(tmp_path)

    def keys(o, acc):
        if isinstance(o, dict):
            for k, v in o.items():
                acc.add(k)
                keys(v, acc)
        elif isinstance(o, list):
            for v in o:
                keys(v, acc)
        return acc

    for name in ("info-json", "e/pm.json", "mirror-json"):
        ks = keys(json.loads(outs[name]), set())
        assert not ks & {"distinct_ratio", "entropy_bits", "ones_fraction", "ksv_header_at", "peak_ratio", "peak_distinct_ratio", "threshold", "pass_distinct", "bank_sha12"}, (name, ks)


def test_sidecar_binds_the_base_without_hashing_a_key_and_repack_round_trips(tmp_path):
    img = image()
    src = tmp_path / "x.bin"
    src.write_bytes(img)
    assert _run(["pm", "extract", src, tmp_path / "e"], tmp_path).exit_code == 0
    doc = json.loads((tmp_path / "e" / "pm.json").read_text())
    assert doc["schema"] == "mstarfw.pm/2" and "sha256" not in doc["source"] and len(doc["source"]["masked_sha256"]) == 64
    assert all("bank_sha12" not in it for it in doc["banks"])
    assert doc["banks"][1]["bank_policy"]["mirror"]["differing_offsets"] == 5 and doc["banks"][0]["bank_policy"] is None
    out = tmp_path / "o.bin"
    r = _run(["pm", "repack", tmp_path / "e", out, "--base", src], tmp_path)
    assert r.exit_code == 0 and out.read_bytes() == img, r.stdout
    # a base that differs inside a masked range still binds (the masked bytes are blanked); one that differs outside does not
    other = bytearray(img)
    other[0x20080 + 0x400] ^= 1
    with pytest.raises(RefusedError, match="not the image"):
        pmcode.splice(bytes(other), doc, {1: (tmp_path / "e" / "pm_bank1.bin").read_bytes()})
    other = bytearray(img)
    other[0x20080 + KEY_B_AT] ^= 1  # inside a withheld bank-1 span
    assert pmcode.splice(bytes(other), doc, {}).data == bytes(other)


def test_an_edit_in_a_withheld_bank_one_span_is_refused_with_offsets_only(tmp_path):
    img = image()
    doc, files = pmcode.sidecar(img, pmcode.banks(img), "x.bin")
    ed = bytearray(files["pm_bank1.bin"])
    ed[KEY_D_AT + 3] = 0x77
    with pytest.raises(RefusedError) as e:
        pmcode.splice(img, doc, {1: bytes(ed)})
    msg = str(e.value)
    assert "masked range" in msg and f"{KEY_D_AT + 3:#x}" in msg
    _no_secret(msg.encode(), "refusal text")
    ed = bytearray(files["pm_bank1.bin"])
    ed[T1[1] + 1] ^= 0x01  # released code can be edited
    assert pmcode.splice(img, doc, {1: bytes(ed)}).changed[0]["bytes"] == 1


def test_check_covered_refuses_a_sidecar_missing_a_bank_level_span(tmp_path):
    img = image()
    doc, _ = pmcode.sidecar(img, pmcode.banks(img), "x.bin")
    pmcode.check_covered(img, doc)
    doc["banks"][1]["masked"] = [m for m in doc["banks"][1]["masked"] if m["kind"] == "key"]
    with pytest.raises(RefusedError, match="does not mask"):
        pmcode.check_covered(img, doc)


def test_mirror_command_prints_counts_and_verdicts_only(tmp_path):
    img = image()
    src = tmp_path / "x.bin"
    src.write_bytes(img)
    r = _run(["pm", "mirror", src, "--json"], tmp_path)
    assert r.exit_code == 0, r.stdout
    pol = json.loads(r.stdout)["data"]["banks"][0]["policy"]
    assert pol["mirror"]["verdict"] == "mirrored" and pol["mirror"]["differing_offsets"] == 5 and pol["mirror"]["dell_reference_differing"] == 20
    assert "differing_runs" not in pol["mirror"] and "reachable" not in pol  # offsets only on request
    r = _run(["pm", "mirror", src, "--no-color"], tmp_path)
    assert "mirrored" in r.stdout and "Dell reference" in r.stdout


# ---- real images (ignored tier: skipped when absent; counts only) ----------------------------------------------------------

def _real(label):
    from imagelib import real_image_paths

    p = real_image_paths().get(label)
    if p is None:
        pytest.skip(f"{label} absent")
    from mstarfw.image import identify

    if p.read_bytes().startswith(identify.LFS_PREFIX):
        pytest.skip("LFS pointer")
    return identify.read_firmware(p)


@pytest.mark.needs_dump
def test_real_dell_mirror_matches_the_documented_twenty_thunk_bytes():
    b0, b1 = pmcode.banks(_real("dell"))
    assert b1.policy.mirror.verdict == "mirrored" and b1.policy.mirror.differing == pmbank.DELL_REFERENCE, (b1.policy.mirror.verdict, b1.policy.mirror.differing)
    assert b0.policy is None and b1.policy.released < b1.policy.used
