"""`mstarfw ghidra prepare`: the inputs it writes; Ghidra only ever runs as a stub here."""

import hashlib
import json
import stat

from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from test_golden import subjects

runner = CliRunner()


def listing(d):
    return "\n".join(f"{p.name} {p.stat().st_size} {hashlib.sha256(p.read_bytes()).hexdigest()[:16]}" for p in sorted(d.iterdir()))


def tiny_index(tmp_path):
    p = tmp_path / "idx.tsv"
    p.write_text("address\tsize\tname\tsubsystem\tconfidence\tevidence\tdetail\n"
                 "0x00200000\t73\tfoo bar\tvideo_pipeline\thigh\tx\td1\n0x00200040\t37\tbaz\tunknown\tlow\ty\td2\n0x00004800\t4\tlow\tunknown\t\t\t\n")
    return p


def test_synthetic_prepare_writes_inputs_and_withholds_partitions(synth_file, tmp_path):
    out = tmp_path / "o"
    r = runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(out), "--index", str(tiny_index(tmp_path)), "--json"])
    assert r.exit_code == 1, r.stdout + r.stderr  # one deliberately out-of-range row is a warning
    mm = json.loads((out / "memory_map.json").read_text())
    assert mm["image_base"] == 0x203800 and mm["language"] == "aeon:LE:32:default"
    assert all(p["exported"] is False for p in mm["partitions"]) and mm["boot_prefix"]["exported"] is False
    plan = json.loads((out / "ghidra_plan.json").read_text())
    assert [f["name"] for f in plan["functions"]] == ["foo_bar", "baz"] and plan["functions"][0]["run"] == 0x203800
    assert plan["functions"][1]["namespace"] is None
    sh = (out / "run_ghidra_headless.sh").read_text()
    assert "analyzeHeadless" in sh and "-noanalysis" in sh and "-loader-baseAddr 0x203800" in sh and "ghidraRun" not in sh
    assert (out / "run_ghidra_headless.sh").stat().st_mode & stat.S_IXUSR
    assert not [p for p in out.iterdir() if p.name.startswith("0")]  # no partition payloads


def test_refuses_overwrite_and_run_needs_home(synth_file, tmp_path):
    out = tmp_path / "o"
    base = ["ghidra", "prepare", str(synth_file), "--out-dir", str(out)]
    assert runner.invoke(app, base).exit_code == 0
    assert runner.invoke(app, base).exit_code == 3
    r = runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(tmp_path / "p"), "--run"])
    assert r.exit_code == 2 and not (tmp_path / "p").exists()


def test_run_uses_only_the_stub_analyze_headless(synth_file, tmp_path):
    home = tmp_path / "ghidra"
    (home / "support").mkdir(parents=True)
    exe = home / "support" / "analyzeHeadless"
    log = tmp_path / "args.log"
    exe.write_text(f'#!/bin/sh\necho "$@" > "{log}"\n')
    exe.chmod(0o755)
    before = listing(home / "support")
    out = tmp_path / "o"
    r = runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(out), "--run", "--ghidra-home", str(home), "--json"])
    assert r.exit_code == 0, r.stdout + r.stderr
    args = log.read_text()
    assert "-import" in args and "aeon_main_app.bin" in args and "-processor aeon:LE:32:default" in args
    assert listing(home / "support") == before  # the install is untouched
    bad = runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(tmp_path / "q"), "--run", "--ghidra-home", str(tmp_path / "none")])
    assert bad.exit_code == 3 and not (tmp_path / "q").exists()


def test_a_run_that_did_not_apply_the_names_is_a_warning(synth_file, tmp_path):
    """analyzeHeadless ends with 0 when the script fails; the script's own file is the proof that it ran."""
    for name, extra, want in (("bad", "", "not-applied"), ("good", 'echo "functions applied: 2, failed: 0" > "$(dirname "$1")/ghidra_applied.txt"', "applied")):
        home = tmp_path / name
        (home / "support").mkdir(parents=True)
        exe = home / "support" / "analyzeHeadless"
        exe.write_text(f"#!/bin/sh\n{extra}\n")
        exe.chmod(0o755)
        r = runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(tmp_path / f"o-{name}"), "--index", str(tiny_index(tmp_path)),
                                "--run", "--ghidra-home", str(home), "--json"])
        assert want in [f["code"] for f in json.loads(r.stdout)["findings"]], r.stdout + r.stderr


def test_the_apply_script_is_java_named_after_its_class(synth_file, tmp_path):
    """Ghidra 12 runs no Python script by itself, and it finds a Java script only when file and class have the same name."""
    out = tmp_path / "o"
    assert runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(out), "--index", str(tiny_index(tmp_path))]).exit_code == 1
    assert "public class GhidraApply extends GhidraScript" in (out / "GhidraApply.java").read_text()
    assert "-postScript GhidraApply.java" in (out / "run_ghidra_headless.sh").read_text()


def test_bad_index_is_an_input_error(synth_file, tmp_path):
    bad = tmp_path / "bad.tsv"
    bad.write_text("x\ty\n1\t2\n")
    assert runner.invoke(app, ["ghidra", "prepare", str(synth_file), "--out-dir", str(tmp_path / "o"), "--index", str(bad)]).exit_code == 3


def test_golden_file_lists(golden, tmp_path):
    for label, p in subjects(tmp_path).items():
        out = tmp_path / f"out-{label}"
        r = runner.invoke(app, ["ghidra", "prepare", str(p), "--out-dir", str(out), "--index", str(tiny_index(tmp_path))])
        text = f"exit={r.exit_code}\n{listing(out) if out.exists() else r.stderr}"
        if out.exists():
            text += "\n--memory_map--\n" + (out / "memory_map.json").read_text()
        golden.compare(f"ghidra-prepare/{label}", text)
    golden.assert_ok()


def test_the_load_address_comes_from_the_image(tmp_path):
    """Not every firmware runs at the Dell's address: the descriptor of the image says where it does."""
    from mstarfw.core import containers

    data = bytearray(synthetic.build_image())
    at = containers.parse_image(bytes(data)).descriptor_at
    assert int.from_bytes(data[at + 4 : at + 8], "little") == 0x200000
    data[at + 4 : at + 8] = (0x180000).to_bytes(4, "little")
    p, idx, out = tmp_path / "x.bin", tmp_path / "i.tsv", tmp_path / "o"
    p.write_bytes(data)
    idx.write_text("address\tsize\tname\n0x00180000\t4\tfirst\n0x00200000\t4\toutside\n")
    r = runner.invoke(app, ["ghidra", "prepare", str(p), "--out-dir", str(out), "--index", str(idx), "--json"])
    doc = json.loads(r.stdout)["data"]
    assert doc["load_address"] == 0x183800 and doc["functions"] == 1, r.stdout + r.stderr
    plan = json.loads((out / "ghidra_plan.json").read_text())
    assert plan["image_base"] == 0x183800 == json.loads((out / "memory_map.json").read_text())["image_base"] and plan["functions"][0]["run"] == 0x183800
    assert "-loader-baseAddr 0x183800" in (out / "run_ghidra_headless.sh").read_text()
