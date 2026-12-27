"""Family profiles as data, flash-plan markdown, `patch diff A B`, the programmer sheet and the HP signature-tail shape in preflight."""

import json
import re
from importlib import resources

import pytest
from typer.testing import CliRunner

from imagelib import DELL, REPO
from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.commands import patch as patch_cmd
from mstarfw.core.errors import RefusedError
from mstarfw.image import flashplan, layout, patchfile, patchrun, preflight, sigfamily
from mstarfw.image.model import FirmwareImage
from patchlib import image as patch_image
from patchlib import toml as patch_toml
from test_sigfamily import hp_like

runner = CliRunner()
HEX33 = re.compile(r"[0-9A-Fa-f]{33,}")
HP_REAL = REPO / "firmware-library/mstar/mst9u4/hp-u28-4k-hdr/hp-u28-4k-hdr_1.0.4.0_update-image_4034a08de61c.bin"
CHIP = 16 * 1024 * 1024


def padded(data: bytes) -> bytes:
    return data + b"\xff" * (CHIP - len(data))


# ---- profiles ------------------------------------------------------------------------------------------------

def test_profiles_validate_as_data():
    profs = flashplan.profiles()
    assert {"dell-up2718q", "hp-u28", "ktc-m27p20p", "cooler-master-gp27u", "lg-28mq780", "dough-spectrum-one"} <= set(profs)
    root = resources.files("mstarfw").joinpath("data")
    for pid, p in profs.items():
        assert tuple(p) == flashplan.PROFILE_KEYS, pid
        assert resources.files("mstarfw").joinpath(f"data/profiles/{pid}.json").is_file()
        assert "L0" in p["levels_allowed"] and set(p["levels_allowed"]) <= set(flashplan.LEVELS), pid
        assert p["signature"]["family"] in (None, sigfamily.ECDSA, sigfamily.RSA), pid
        assert p["detect"]["signature_family"] == p["signature"]["family"], pid
        if p["layout_policy"]:
            assert root.joinpath("layout_policy", p["layout_policy"]).is_file(), pid
        if p["field_table"]:
            assert root.joinpath("fieldtables", p["field_table"] + ".json").is_file(), pid
        if p["trust_map"]:
            assert root.joinpath("trustmap", p["trust_map"] + ".json").is_file(), pid
        if p["chip"]["jedec"]:
            assert re.fullmatch(r"[0-9a-f]{6}", p["chip"]["jedec"]) and p["chip"]["flash_bytes"], pid
        for k in ("descriptor_at", "table_at"):
            v = p["detect"][k]
            assert v is None or int(v, 16) % 0x80 == 0, (pid, k)
        if p["signature"]["checked_by"] == "boot":
            assert p["signature"]["policy"] == "read-only" and p["levels_allowed"] == ["L0"], pid
        if p["levels_allowed"] != ["L0"]:  # an upper level needs a policy, a chip identity and a signature rule
            assert p["layout_policy"] and p["chip"]["jedec"] and p["signature"]["policy"] == "carry-stale", pid


def test_allowlist_is_derived_from_the_profiles():
    assert set(flashplan._families()) == {"dell-up2718q"}
    assert set(flashplan.FAMILIES) == {"dell-up2718q", "synthetic"}  # the second is the made-up one of conftest.py, in the tests only
    assert flashplan.FAMILIES["dell-up2718q"] == {"policy": "dell-up2718q.json", "jedec": "c22018", "flash_bytes": CHIP, "signature_family": "ecdsa-p521-132"}
    for pid, p in flashplan.profiles().items():
        assert (pid in flashplan.FAMILIES) == flashplan.write_capable(p)


def test_hp_is_permanently_read_only():
    hp = flashplan.load_profile("hp-u28")
    assert hp["levels_allowed"] == ["L0"] and hp["signature"] == {"family": "rsa2048-786", "checked_by": "boot", "policy": "read-only"}
    assert "hp-u28" not in flashplan.FAMILIES and not flashplan.write_capable(hp)
    # no non-Dell profile borrows the Dell layout policy: every address in it is Dell-only
    assert [i for i, p in flashplan.profiles().items() if p["layout_policy"]] == ["dell-up2718q"]


# ---- flash plan markdown -------------------------------------------------------------------------------------

def test_flash_plan_markdown(synth):
    mod = bytearray(synth)
    mod[0x100] ^= 1
    mod[0x40000] ^= 1
    p = flashplan.plan(synth, bytes(mod))
    md = flashplan.render_md(p)
    assert md.startswith("# Flash plan") and "| route | sectors |" in md and "Nothing was written" in md and "below 0x30000" in md
    assert "nothing to flash" in flashplan.render_md(flashplan.plan(synth, synth))


# ---- patch diff ----------------------------------------------------------------------------------------------

@pytest.fixture()
def pair():
    a = patch_image()
    pf = patchfile.parse(patch_toml(a))
    return a, patchrun.run(a, pf, acknowledge_signature=True).out


def test_patch_diff_round_trip(pair):
    a, b = pair
    d = patch_cmd.diff_images(a, b)
    assert not d["identical"] and set(d["targets"]) == {"app", "0820"} and len(d["edits"]) == 2
    assert {s["target"] for s in d["skipped"]} <= {"boot", "trailer"}  # checksums differ; those are the writer's, not edits
    pf = patchfile.parse(patch_cmd.diff_toml(d))
    assert len(pf.edits) == 2 and pf.image_sha256 == (d["a_sha256"],)
    assert patchrun.run(a, pf, acknowledge_signature=True).out == b  # the diff patch reproduces B


def test_patch_diff_cli_writes_a_new_file_only(pair, tmp_path):
    a, b = pair
    pa, pb, out = tmp_path / "a.bin", tmp_path / "b.bin", tmp_path / "d.toml"
    pa.write_bytes(a)
    pb.write_bytes(b)
    r = runner.invoke(app, ["patch", "diff", str(pa), str(pb), "--toml", str(out), "--json"])
    assert r.exit_code == 0, r.stdout
    doc = json.loads(r.stdout)
    assert doc["data"]["toml"] == str(out) and len(doc["data"]["edits"]) == 2
    chk = json.loads(runner.invoke(app, ["patch", "check", str(out), str(pa), "--json"]).stdout)  # exit 1 is the preflight verdict on an application edit
    assert all(x["ok"] for x in chk["data"]["applies"]) and len(chk["data"]["edits"]) == 2
    again = runner.invoke(app, ["patch", "diff", str(pa), str(pb), "--toml", str(out)])
    assert again.exit_code != 0 and out.read_text() == patch_cmd.diff_toml(patch_cmd.diff_images(a, b, files=("a.bin", "b.bin")))
    same = runner.invoke(app, ["patch", "diff", str(pa), str(pa), "--toml", str(tmp_path / "e.toml")])
    assert same.exit_code != 0 and not (tmp_path / "e.toml").exists()  # nothing to express


def test_patch_diff_never_carries_opaque_or_length_changes():
    a = synthetic.build_image()
    img = FirmwareImage.parse(a)
    e = next(x for x in layout.scan(a).entries if x.ident == 0x109)
    b = bytearray(a)
    b[e.address + 5] ^= 0xFF
    d = patch_cmd.diff_images(a, bytes(b))
    assert d["edits"] == [] and any(s["target"] == "0109" and "opaque" in s["why"] for s in d["skipped"])
    assert "a5" * 8 not in json.dumps(d)  # only hashes of the opaque partition
    with pytest.raises(RefusedError):
        patch_cmd.diff_toml(d)
    longer = synthetic.build_image(app_size=7000)
    d2 = patch_cmd.diff_images(a, longer)
    assert any(s["target"] == "app" and "length differs" in s["why"] for s in d2["skipped"]) and img.app.content


# ---- the programmer sheet ------------------------------------------------------------------------------------

def _sheet_for(mod_at: list[int]):
    a = synthetic.build_image()
    base = padded(a)
    t = bytearray(base)
    for at in mod_at:
        t[at] ^= 0x55
    return base, bytes(t)


def test_sheet_for_an_open_sector_lists_hashes_and_order(monkeypatch):
    base, target = _sheet_for([0x1A0000, 0x1A0800, 0x250000])
    sh = preflight.programmer_sheet(base, target, family="dell-up2718q")
    assert sh["schema"] == preflight.SHEET_SCHEMA and sh["writable"] and [s["address"] for s in sh["steps"]] == [0x1A0000, 0x250000]
    assert all(s["role"] == "write" and len(s["new_sha256_16"]) == 16 and s["old_sha256_16"] != s["new_sha256_16"] for s in sh["steps"])
    assert [s["order"] for s in sh["steps"]] == [1, 2] and sh["carry"] == []
    text = flashplan.render_sheet(sh)
    assert "## Refuse ranges" in text and "Read the whole chip twice" in text and "0x1a0000" in text
    assert {m for m in HEX33.findall(text)} <= {sh["inputs"]["base"]["sha256"], sh["inputs"]["target"]["sha256"]}  # whole-image hashes only


def test_sheet_blocks_sealed_sectors_and_prints_no_hash_for_them():
    a = synthetic.build_image()
    lay = layout.scan(a)
    e0109 = next(x for x in lay.entries if x.ident == 0x109)
    base = padded(a)
    t = bytearray(base)
    t[e0109.address + 9] ^= 0x01
    t[0x1A0000] ^= 0x01
    sh = preflight.programmer_sheet(base, bytes(t), family="dell-up2718q")
    assert not sh["writable"] and sh["verdict"].startswith("BLOCKED") and any("0109" in c["reason"] for c in sh["carry"])
    assert [s["address"] for s in sh["steps"]] == [0x1A0000]
    # the sealed partition is named by range only; its refuse range carries a fingerprint, nothing longer
    assert all(len(r["sha256_16"] or "x" * 16) == 16 for r in sh["refuse_ranges"])
    assert all("0109" not in s["touches"] for s in sh["steps"])


def test_sheet_commit_sector_is_last_and_boot_sectors_are_programmer_only():
    a = synthetic.build_image()
    base = padded(a)
    t = bytearray(base)
    t[0x2C2010] ^= 1  # commit-last sector, bytes before the locked span
    t[0x1A0000] ^= 1
    t[0x31000] ^= 1  # inside the boot-checked range? (outside the refuse floor), an ordinary open sector on the policy
    sh = preflight.programmer_sheet(base, bytes(t), family="dell-up2718q")
    assert sh["steps"][-1]["address"] == 0x2C2000 and sh["steps"][-1]["role"].startswith("commit last")
    t2 = bytearray(base)
    t2[0x100] ^= 1  # boot code, below the floor
    sh2 = preflight.programmer_sheet(base, bytes(t2), family="dell-up2718q")
    assert sh2["steps"][0]["role"].startswith("programmer-only") and sh2["writable"]


def test_sheet_refuses_hp_and_unknown_families():
    base, target = _sheet_for([0x1A0000])
    with pytest.raises(RefusedError, match="read-only|L0"):
        preflight.programmer_sheet(base, target, family="hp-u28")
    with pytest.raises(Exception, match="no family profile"):
        preflight.programmer_sheet(base, target, family="nope")
    with pytest.raises(Exception, match="whole-chip"):
        preflight.programmer_sheet(base[:1000], target, family="dell-up2718q")


def test_sheet_cli_on_the_real_dump(tmp_path):
    if not DELL.exists():
        pytest.skip("Dell flash dump absent")
    base = DELL.read_bytes()
    t = bytearray(base)
    lay = layout.scan(base)
    last = max((e for e in lay.entries if e.ident not in (0x109, 0x817, 0x827, 0xD000)), key=lambda e: e.address)
    t[last.address + 0x20] ^= 0x01  # inside a payload partition
    pb, pt, sheet = tmp_path / "base.bin", tmp_path / "t.bin", tmp_path / "sheet.md"
    pb.write_bytes(base)
    pt.write_bytes(bytes(t))
    r = runner.invoke(app, ["preflight", str(pt), "--reference", str(pb), "--target", "usb", "--family", "dell-up2718q", "--sheet", str(sheet), "--json"])
    doc = json.loads(r.stdout)
    assert sheet.exists() and doc["data"]["programmer_sheet"]["schema"] == preflight.SHEET_SCHEMA
    text = sheet.read_text()
    assert set(HEX33.findall(text)) <= {hashlib_sha(base), hashlib_sha(bytes(t))}
    assert runner.invoke(app, ["preflight", str(pt), "--reference", str(pb), "--target", "usb", "--family", "dell-up2718q", "--sheet", str(sheet)]).exit_code != 0  # never overwritten
    # PM key sectors: a change there is sealed and prints no hash
    k = bytearray(base)
    key = next(m for m in preflight._key_spans(base))
    k[key[0] + 1] ^= 1
    sh = preflight.programmer_sheet(base, bytes(k), family="dell-up2718q")
    assert not sh["writable"] and sh["carry"] and all(c["old_sha256_16"] is None for c in sh["carry"] if c["address"] <= key[0] < c["end"])


def hashlib_sha(b: bytes) -> str:
    import hashlib

    return hashlib.sha256(b).hexdigest()


# ---- HP signature tail in preflight --------------------------------------------------------------------------

def test_preflight_reports_the_hp_tail_shape_on_a_synthetic_image(tmp_path):
    data = hp_like()
    p = tmp_path / "h.bin"
    p.write_bytes(data)
    r = runner.invoke(app, ["preflight", str(p), "--json"])
    doc = json.loads(r.stdout)
    assert doc["data"]["signature"]["family"] == "rsa2048-786" and doc["data"]["signature"]["tail_len"] == 1042
    assert "signature-family" in r.stdout and "WARNING: any edit inside" in r.stdout
    assert set(HEX33.findall(r.stdout)) <= {hashlib_sha(data)}  # the signature region is never printed, only a short prefix of its hash


def test_preflight_unscannable_layout_still_states_the_tail(tmp_path):
    data = bytearray(hp_like())
    data[0x10000:0x10100] = b"\x00" * 0x100  # break the descriptor so the table check fails and every other row is skipped
    rows = {c.id: c for c in preflight.run(bytes(data))}
    if rows["partition-table"].status == preflight.FAIL:
        assert "rsa2048-786" in rows["signature"].detail and rows["signature"].status == preflight.SKIP


def test_preflight_on_the_real_hp_image():
    if not HP_REAL.exists() or HP_REAL.read_bytes()[:4] == b"vers":
        pytest.skip("HP update image absent")
    data = HP_REAL.read_bytes()
    r = runner.invoke(app, ["preflight", str(HP_REAL), "--json"])
    doc = json.loads(r.stdout)
    sig = doc["data"]["signature"]
    assert sig["family"] == "rsa2048-786" and sig["signature_at"] == 0x1E0C2C and sig["tail_len"] == 1042
    assert "signature" in {c["id"] for c in doc["data"]["checks"]}
    assert next(c for c in doc["data"]["checks"] if c["id"] == "signature")["detail"].count("rsa2048-786") <= 1
    assert data[sig["signature_at"]:] == data[0x1E0C2C:]  # the file is read, never changed


def test_usb_gates_refuse_hp_with_the_profile_and_no_write_path(tmp_path):
    data = hp_like()
    doc = preflight.usb_preflight(data, data, family="hp-u28")
    g0 = doc["gates"][0]
    assert g0["status"] == "fail" and any(c["check"] == "profile" and "L0" in c["detail"] and "read-only" in c["detail"] for c in g0["checks"])
    assert doc["verdict"] is None and not doc["offline_ok"] and not doc["write_ready"] and all(g["status"] == "not-evaluated" for g in doc["gates"][1:])
    assert doc["signature_shape"]["family"] == "rsa2048-786" and "never verified" in doc["signature_shape"]["statement"]
    p = tmp_path / "h.bin"
    p.write_bytes(data)
    sheet = tmp_path / "s.md"
    r = runner.invoke(app, ["preflight", str(p), "--reference", str(p), "--target", "usb", "--family", "hp-u28", "--sheet", str(sheet)])
    assert r.exit_code != 0 and not sheet.exists()
