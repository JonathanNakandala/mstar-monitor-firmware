"""The optional `--alias` column. Our name is primary; an alias is a vendor spelling plus a source
pointer from function_aliases.tsv. Without `--alias` the output is byte-identical to before (the goldens guard that)."""

import json

import pytest
import typer
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.commands import impact as impact_cmd
from mstarfw.commands import regs as regs_cmd
from mstarfw.core.errors import MstarfwError
from mstarfw.image import impact as impact_lib
from mstarfw.image.aliases import HEADER, Aliases
from mstarfw.image.transfer import LABEL_SHIFT
from test_regs import FACTS, HANDLES, OOS, REFS
from test_regs import runner as regs_runner
from test_transfer import make_funcs, make_listing

runner = CliRunner()
TABLE = "\t".join(HEADER) + "\n" + "0x04a89\triu_read8\tVENDOR_ReadByte\ttable row 1\tC\n" + "0x04ab4\tdelay_us\tVENDOR_Delay\ttable row 2\tI\n"


@pytest.fixture()
def table(tmp_path):
    p = tmp_path / "aliases.tsv"
    p.write_text(TABLE)
    return p


def test_load_lookup_and_bad_header(table, tmp_path):
    a = Aliases.load(table)
    assert a.text("riu_read8") == "VENDOR_ReadByte" and a.pointer("delay_us") == "table row 2"
    assert a.text("riu_read8+0x10") == "VENDOR_ReadByte" and a.get("nope") is None and a.text("nope") == ""
    bad = tmp_path / "bad.tsv"
    bad.write_text("a\tb\n1\t2\n")
    with pytest.raises(MstarfwError):
        Aliases.load(bad)


def names_args(tmp_path, names):
    funcs = make_funcs(6, seed=5)
    sl, ss = make_listing(funcs, 0x204000)
    dl, _ = make_listing(funcs[3:] + funcs[:3], 0x300000, jal_to=0x310000, vary=0x40)
    (tmp_path / "src.lst").write_text("\n".join(sl) + "\n")
    (tmp_path / "dst.lst").write_text("\n".join(dl) + "\n")
    (tmp_path / "index.tsv").write_text("address\tsize\tname\tsubsystem\n" + "".join(
        f"0x{s - LABEL_SHIFT:08x}\t{len(b) * 3 + 2}\t{names[i % len(names)]}\tosd_menu\n" for i, (s, b) in enumerate(zip(ss, funcs))))
    (tmp_path / "fw.bin").write_bytes(synthetic.build_image())
    return ["names", "transfer", "--from", str(tmp_path / "fw.bin"), "--index", str(tmp_path / "index.tsv"), "--to", str(tmp_path / "fw.bin"),
            "--from-listing", str(tmp_path / "src.lst"), "--to-listing", str(tmp_path / "dst.lst"), "--no-color"]


def test_names_transfer_alias_column_and_tsv(table, tmp_path):
    args = names_args(tmp_path, ["riu_read8", "delay_us", "plain_2", "plain_3", "plain_4", "plain_5"])
    plain = runner.invoke(app, args + ["--json", "--tsv", str(tmp_path / "p.tsv")])
    withal = runner.invoke(app, args + ["--json", "--alias", "--alias-file", str(table), "--tsv", str(tmp_path / "a.tsv")])
    assert plain.exit_code == 0 and withal.exit_code == 0, plain.output + withal.output
    pj, aj = json.loads(plain.stdout), json.loads(withal.stdout)
    assert "alias" not in pj["data"] and aj["data"]["alias"] is True
    assert all("alias" not in r for r in pj["data"]["rows"])
    rows = aj["data"]["rows"]
    assert any(r["name"] == "riu_read8" and r["alias"] == "VENDOR_ReadByte" and r["alias_pointer"] == "table row 1" for r in rows)
    assert all(r["alias"] == "" for r in rows if r["name"].startswith("plain_"))
    p = (tmp_path / "p.tsv").read_text().splitlines()
    a = (tmp_path / "a.tsv").read_text().splitlines()
    assert a[0] == p[0] + "\talias\talias_pointer"  # our columns first and unchanged
    assert [x.split("\t")[:14] for x in a] == [x.split("\t")[:14] for x in p]
    assert not any("VENDOR_" in x.split("\t")[1] for x in a[1:])  # never primary
    text = runner.invoke(app, args + ["--alias", "--alias-file", str(table)]).stdout
    assert "alias" in text and "VENDOR_ReadByte" in text
    assert "VENDOR_ReadByte" not in runner.invoke(app, args).stdout


def test_ghidra_prepare_alias_in_plan(table, synth_file, tmp_path):
    idx = tmp_path / "idx.tsv"
    idx.write_text("address\tsize\tname\tsubsystem\tconfidence\tevidence\tdetail\n0x00200000\t73\tdelay_us\tunknown\thigh\tx\td\n0x00200100\t8\tother\tunknown\t\t\t\n")
    o1, o2 = tmp_path / "o1", tmp_path / "o2"
    base = ["ghidra", "prepare", str(synth_file), "--index", str(idx), "--json"]
    assert runner.invoke(app, base + ["--out-dir", str(o1)]).exit_code == 0
    assert runner.invoke(app, base + ["--out-dir", str(o2), "--alias", "--alias-file", str(table)]).exit_code == 0
    p1, p2 = (json.loads((o / "ghidra_plan.json").read_text())["functions"] for o in (o1, o2))
    assert all("alias" not in f for f in p1)
    assert [{k: v for k, v in f.items() if not k.startswith("alias")} for f in p2] == p1
    assert p2[0]["alias"] == "VENDOR_Delay" and p2[0]["alias_pointer"] == "table row 2" and p2[1]["alias"] == ""
    assert (o1 / "memory_map.json").read_text() == (o2 / "memory_map.json").read_text()


def test_impact_report_alias_column(table):
    from mstarfw.image import search

    index = [search.Function(0x200000, 0x100, "delay_us"), search.Function(0x200200, 0x100, "other")]
    chs = [impact_lib.Change("app", "code", 0x10, 2)]  # run-time 0x203810, label 0x200010: inside delay_us
    plain = impact_cmd.build_report(chs, {"r": []}, {}, "s", index)
    al = impact_cmd.build_report(chs, {"r": []}, {}, "s", index, Aliases.load(table))
    assert "alias" not in plain.data["changes"][0] and al.data["changes"][0]["function"] == plain.data["changes"][0]["function"]
    assert al.data["changes"][0]["function"] == "delay_us+0x10" and al.data["changes"][0]["alias"] == "VENDOR_Delay"
    assert any("alias" in t.columns for sec in al.sections for t in sec.tables)
    assert not any("alias" in t.columns for sec in plain.sections for t in sec.tables)


def test_regs_who_touches_alias_column(table, tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    facts = json.loads(json.dumps(FACTS))
    facts["sequences"]["hdmi.rx_pkt_flags"][0]["fn"] = "riu_read8"
    for n, t in (("refs.tsv", REFS), ("handles.tsv", HANDLES), ("out_of_scope.tsv", OOS), ("facts.json", json.dumps(facts))):
        (root / n).write_text(t)
    a = typer.Typer()
    regs_cmd.register(a)
    base = ["regs", "who-touches", "0x173002", "--data-dir", str(root), "--json"]
    plain = json.loads(regs_runner.invoke(a, base).stdout)["data"]
    withal = json.loads(regs_runner.invoke(a, base + ["--alias", "--alias-file", str(table)]).stdout)["data"]
    s0, s1 = plain["named_bits"][0]["sequences"][0], withal["named_bits"][0]["sequences"][0]
    assert "alias" not in s0 and s1["alias"] == "VENDOR_ReadByte" and s1["fn"] == "riu_read8"
    again = json.loads(regs_runner.invoke(a, base).stdout)["data"]  # the shared data was not mutated
    assert again == plain
