"""Cross-firmware matrix pieces on synthetic data, plus the real KTC / GP27U / Dell files when present."""

import json
import random

import pytest
from imagelib import DELL, GP27U, KTC
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core import containers
from mstarfw.image import emulator_only, facts, flashplan
from mstarfw.matrix import functions as F
from mstarfw.matrix import report as R
from mstarfw.matrix import runs, vcp
from mstarfw.matrix import strings as S

runner = CliRunner()
CAP = (b"prot(monitor)type(lcd)MStarcmds(01 02 03 07 0C E3 F3)vcp(02 04 10 12 14(05 08) 60(11 12) AC E0 F1)mccs_ver(2.1)mswhql(1))")


def rnd(n, seed):
    r = random.Random(seed)
    return bytes(r.randrange(256) for _ in range(n))


def test_capability_parse_keeps_codes_and_ignores_sub_values():
    c = facts.capability(b"\0\0" + CAP + b"\0")
    assert c["family"] == "MStar" and c["model"] is None
    assert c["vcp_codes"] == ["02", "04", "10", "12", "14", "60", "AC", "E0", "F1"]
    d = facts.capability(b"prot(monitor)type(lcd)model(UP2718Q)cmds(01)vcp(02 10)mccs_ver(2.1))")
    assert d["model"] == "UP2718Q" and d["vcp_codes"] == ["02", "10"]
    assert facts.capability(b"nothing here") == {}


def test_pm_layout_finds_banks_and_trailing_fill():
    data = bytearray(b"\xff" * 0x40000)
    data[0x10080:0x10100] = b"\x01" * 0x80
    data[0x20080:0x20090] = b"\x02" * 0x10
    lay = facts.pm_layout(bytes(data))
    assert [(b["code_start"], b["code_end"]) for b in lay] == [(0x10080, 0x10100), (0x20080, 0x20090)]
    assert facts.pm_layout(b"\xff" * 0x40000) == []


def test_shared_runs_detect_shifted_copies():
    core = rnd(4000, 1)
    a = rnd(1000, 2) + core + rnd(1000, 3)
    b = rnd(300, 4) + core + rnd(2000, 5)
    st = runs.pair_stats(a, b, 256)
    assert st["largest_run"] >= 4000 and st["runs"] == 1
    assert st["dominant_shift"] == 300 - 1000 and st["same_offset_bytes"] == 0
    c = runs.pair_stats(a, a, 256)
    assert c["of_a"] == 1.0 and c["shifted_fraction_of_shared"] == 0.0


def test_shingle_coverage():
    a = rnd(2000, 6)
    b = rnd(100, 7) + a[500:1500] + rnd(100, 8)
    cov = runs.shingle_coverage(a, b, 32)
    assert 0.45 <= cov["of_a"] <= 0.5
    assert runs.shingle_coverage(a, a)["of_a"] == 1.0
    assert runs.shingle_coverage(b"short", b"x")["covered"] == 0


def test_string_sets_and_features():
    a = {"HDMI 2.1 FRL link", "plain text one", "USB download done"}
    b = {"plain text one", "PCHDR test pattern", "DSC enabled"}
    assert S.diff_sets(a, b)["common"] == 1
    assert S.only_in(b, a, pattern="DSC|PCHDR") == ["PCHDR test pattern", "DSC enabled"]
    fm = S.feature_matrix({"a": a, "b": b})
    assert fm["HDMI 2.1 / FRL"] == {"a": 1, "b": 0} and fm["DSC"] == {"a": 0, "b": 1} and fm["USB download"] == {"a": 1, "b": 0}


def test_vcp_matrix_lists_codes_only_in_one_firmware():
    other = CAP.replace(b"E0 F1", b"FD")
    m = vcp.code_matrix({"x": CAP, "y": other})
    assert m["only_in_one"]["E0"] == ["x"] and m["only_in_one"]["FD"] == ["y"] and "10" not in m["only_in_one"]
    assert m["vendor_codes_e0_f2"] == {"x": ["E0", "F1"], "y": []}


def test_function_matching_finds_moved_code_and_misses_absent_code(tmp_path):
    pytest.importorskip("numpy")
    f1, f2, f3 = rnd(300, 11), rnd(260, 12), rnd(280, 13)
    ref = f1 + f2 + f3
    other = rnd(777, 14) + f3 + rnd(500, 15) + f1  # f2 is absent, the rest moved
    idx = tmp_path / "idx.tsv"
    idx.write_text("address\tsize\tname\tsubsystem\n"
                   f"{F.DELL_BASE:#x}\t300\tfn_a\tx\n{F.DELL_BASE + 300:#x}\t260\tfn_b\tx\n{F.DELL_BASE + 560:#x}\t280\tfn_c\ty\n"
                   f"{F.DELL_BASE + 900:#x}\t10\ttiny\ty\n")
    fns = F.load_index(idx)
    assert [f["name"] for f in fns] == ["fn_a", "fn_b", "fn_c"]
    rows = {r["name"]: r for r in F.match_functions(ref, fns, other)}
    assert rows["fn_a"]["matched"] and rows["fn_a"]["other_offset"] == 777 + 280 + 500
    assert rows["fn_c"]["matched"] and rows["fn_c"]["other_offset"] == 777
    assert not rows["fn_b"]["matched"]
    cov = F.coverage(list(rows.values()))
    assert cov["matched"] == 2 and cov["largest_unmatched"][0]["name"] == "fn_b"
    gaps = F.new_regions(list(rows.values()), len(other), min_bytes=400)
    assert any(g["offset"] == 777 + 280 for g in gaps)


@pytest.fixture()
def two_images(tmp_path):
    out = {}
    for n, seed in (("x", 1), ("y", 2)):
        p = tmp_path / f"{n}.bin"
        p.write_bytes(synthetic.build_image(app_size=9000))
        out[n] = p
    return out


def test_build_and_render_report_on_synthetic_images(two_images):
    res = R.build(two_images, None, {"runs", "functions", "tables"})
    assert res["identity"]["x"]["kind"] == "update-package" and res["identity"]["x"]["soc"] is None
    md = R.render_markdown(res)
    assert "## Identity" in md and "## Which comparisons mean something" in md and "## Application shared runs" not in md


def test_cli_matrix_refuses_overwrite_and_bad_section(two_images, tmp_path):
    files = [str(p) for p in two_images.values()]
    rep = tmp_path / "r.md"
    r = runner.invoke(app, ["matrix", *files, "--only", "identity", "--only", "partitions", "--report", str(rep)])
    assert r.exit_code == 0, r.output
    assert "## Partition sets" in rep.read_text()
    again = runner.invoke(app, ["matrix", *files, "--only", "identity", "--report", str(rep)])
    assert again.exit_code == 3
    bad = runner.invoke(app, ["matrix", *files, "--only", "nonsense"])
    assert bad.exit_code == 2


def test_check_names_the_update_package_case(tmp_path):
    f = tmp_path / "pkg.bin"
    f.write_bytes(synthetic.build_dough_like())
    r = runner.invoke(app, ["check", str(f)])
    assert "[INFO] update-package" in r.output and "possible-signature" not in r.output
    sigf = tmp_path / "sig.bin"
    sigf.write_bytes(synthetic.build_image(signature=True))
    assert "update-package" not in runner.invoke(app, ["check", str(sigf)]).output


# ---- real files --------------------------------------------------------------------------------------------


@pytest.mark.needs_dump
def test_real_identity_of_ktc_and_gp27u():
    if not (KTC.exists() and GP27U.exists()):
        pytest.skip("firmware absent")
    k, g = facts.gather(KTC, "ktc"), facts.gather(GP27U, "gp")
    assert (k.fw_version, k.factory_date, k.sda) == ("M2720 2.0.3A", "20221202", "KSDA22110499")
    assert (g.fw_version, g.factory_date, g.sda) == ("V1.45", "20240426", "KSDA24040366")
    assert k.kind == g.kind == "update-package" and k.soc == "MST9U4" and k.sdk_build == "Nov 15 2018"
    assert len(k.pm_layout) == 2 and k.pm_builds[1] == "Mar 28 2023" and g.pm_builds[1] == "Mar 14 2023"
    assert "E0" not in k.vcp_codes and "FD" in k.vcp_codes
    # The product EDIDs are in partition 010F, input chip firmware, released on these images (REL-9).
    assert {"M27P20P", "PG27P5U"} <= {e["name"] for e in k.edids} and {"GP27-FUS", "PG27P5U"} <= {e["name"] for e in g.edids}


@pytest.mark.needs_dump
def test_real_dell_has_the_vendor_codes_and_ktc_does_not():
    if not (KTC.exists() and DELL.exists()):
        pytest.skip("firmware absent")
    res = R.build({"dell": DELL, "ktc": KTC}, None, set(R.SECTIONS) - {"vcp"})
    assert set(res["vcp"]["vendor_codes_e0_f2"]["dell"]) >= {"E0", "F0", "F1", "F2"} and res["vcp"]["vendor_codes_e0_f2"]["ktc"] == []


@pytest.mark.slow
@pytest.mark.needs_dump
def test_real_ktc_gp27u_share_over_half_of_the_application():
    if not (KTC.exists() and GP27U.exists()):
        pytest.skip("firmware absent")
    full = R.build({"ktc": KTC, "gp": GP27U}, None, {"identity", "timeline", "partitions", "functions", "strings", "vcp", "tables", "fonts"})
    p = full["runs"]["pairs"]["ktc|gp"]
    assert 0.55 <= p["of_a"] <= 0.62 and p["largest_run"] > 500_000
    assert full["pm"]["pairs"]["ktc|gp|bank1"]["of_a"] > 0.2


@pytest.mark.needs_dump
def test_flash_plan_does_not_invent_a_secure_r2_partition_for_packages():
    if not (KTC.exists() and GP27U.exists()):
        pytest.skip("firmware absent")
    assert flashplan.plan(KTC.read_bytes(), GP27U.read_bytes())["touches"]["secure_r2_0109"] is False
    r = runner.invoke(app, ["flash-plan", str(KTC), str(GP27U), "--json"])
    doc = json.loads(r.output)  # there is a plan for the Dell UP2718Q only
    assert r.exit_code == 0 and doc["plan"] is None and "There is no flash plan for the KTC M27P20P" in doc["message"]


def test_flash_plan_of_a_made_up_package_and_of_another_monitor(tmp_path, monkeypatch):
    data = synthetic.build_dough_like()
    entry = containers.find_table(data) + 14
    without = data[:entry] + b"\x01\x30" + data[entry + 2:]  # its first partition is not 0109 any more
    touched = [flashplan.plan(d, bytes(len(d)))["touches"]["secure_r2_0109"] for d in (data, without)]
    assert data[entry:entry + 2] == b"\x01\x09" and touched == [True, False]
    path = tmp_path / "package.bin"
    path.write_bytes(data)
    monkeypatch.setattr(emulator_only, "family_of", lambda _: "ktc-m27p20p")
    doc = json.loads(runner.invoke(app, ["flash-plan", str(path), str(path), "--json"]).output)
    assert doc["plan"] is None and "never flash it" in doc["message"]


def test_extract_manifest_records_package_kind_and_pm_layout_without_writing_pm_code(tmp_path):
    f = tmp_path / "pkg.bin"
    f.write_bytes(synthetic.build_dough_like())
    out = tmp_path / "out"
    r = runner.invoke(app, ["extract", str(f), "--out", str(out)])
    assert r.exit_code == 0, r.output
    m = json.loads((out / "manifest.json").read_text())
    assert m["package"] == "update-package" and isinstance(m["pm_layout"], list)
    assert not list(out.rglob("*pm*bank*"))
