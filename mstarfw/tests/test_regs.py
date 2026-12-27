"""`regs who-touches`: synthetic data directory (no vendor image), real data smoke checks, goldens in tests/golden/regs/ (own harness)."""

import json

import pytest
import typer
from typer.testing import CliRunner

from mstarfw.commands import regs as cmd
from mstarfw.core.errors import FormatError
from mstarfw.image import regxref as lib
from mstarfw.report import render as rr  # the function

app = typer.Typer()
cmd.register(app)
runner = CliRunner()

REFS = ("fw\tinsn_addr\thandle\tkind\tcallee\targs\n"
        "dell\t100\t0x173002\tconst\t2000\tr4=0x1;r5=0x2\n"
        "ktc\t200\t0x173002\tconst\t\t\n"
        "ktc\t210\t0x172c1e\tconst\t\t\n"
        "lg\t300\t0x170264\tconst\t2000\t\n"
        "dell\t110\t0x172d44\tmem\t\t\n")
HANDLES = "handle\tspec_id\n0x173002\thdmi.rx_pkt_flags\n0x170264\t\n"
OOS = "register\tfamily\treason\tevidence\n0x172c1e\tKTC;GP27U\tpanel DP transmitter PHY [C]\tx\n"
FACTS = {"registers": {"0x173002": [{"id": "hdmi.rx_pkt_flags", "width_bits": 16, "access": "W1C", "tag": "C",
                                      "fields": [{"bits": "0", "name": "rx_mpeg_if", "meaning": "InfoFrame seen", "tag": "C"}]}]},
         "sequences": {"hdmi.rx_pkt_flags": [{"seq": "SEQ-x", "fn": "0x00213826", "op": "read"}]}}


@pytest.fixture()
def root(tmp_path):
    (tmp_path / "refs.tsv").write_text(REFS)
    (tmp_path / "handles.tsv").write_text(HANDLES)
    (tmp_path / "out_of_scope.tsv").write_text(OOS)
    (tmp_path / "facts.json").write_text(json.dumps(FACTS))
    return tmp_path


def run(root, *args):
    return runner.invoke(app, ["regs", "who-touches", *args, "--data-dir", str(root)])


def test_known_register_returns_rows_and_named_bits(root):
    d = lib.load(root)
    rep = cmd.build_report("0x173002", data=d)
    assert rep.data["site_count"] == 2 and not rep.data["out_of_scope"]
    assert [s["firmware"] for s in rep.data["sites"]] == ["dell", "ktc"]
    assert rep.data["named_bits"][0]["fields"][0]["name"] == "rx_mpeg_if" and rep.exit_code == 0


def test_out_of_scope_flagged_exact_and_by_bank(root):
    d = lib.load(root)
    r = cmd.build_report("0x172c1e", data=d)
    assert r.exit_code == 1 and r.data["out_of_scope"][0]["reason"] == "panel DP transmitter PHY"
    r2 = cmd.build_report("0x172d44", data=d)
    assert r2.data["out_of_scope"] and "172c" in r2.data["out_of_scope"][0]["reason"]


def test_bank_wildcard_spec_id_and_family_filter(root):
    d = lib.load(root)
    assert cmd.build_report("0x1730xx", data=d).data["site_count"] == 2
    assert cmd.build_report("hdmi.rx_pkt_flags", data=d).data["range"] == [0x173002, 0x173002]
    assert cmd.build_report("0x173002", family="ktc", data=d).data["site_count"] == 1
    assert cmd.build_report("0x1ffff0", data=d).findings[0].code == "no-sites"


def test_bad_input_is_input_error(root):
    with pytest.raises(FormatError):
        cmd.build_report("zz", data=lib.load(root))
    assert run(root, "nonsense.id").exit_code == 3


@pytest.mark.parametrize("fmt", ["text", "json", "md", "html"])
def test_formats_render(root, fmt, golden):
    r = run(root, "0x173002", "--format", fmt)
    assert r.exit_code == 0, r.output
    if fmt == "json":
        assert json.loads(r.stdout)["command"] == "regs who-touches"
    golden.compare(f"regs/who-touches-synthetic-{fmt}", r.stdout)
    golden.assert_ok()


def test_shipped_data_known_hdmi_register():
    d = lib.load()
    rep = cmd.build_report("0x2f40", data=d)
    assert rep.data["spec_id"] == "hdmi.hpd" and {s["firmware"] for s in rep.data["sites"]} >= {"dell", "ktc", "gp27u", "lg"}
    assert rep.data["site_count"] == 48 and rep.data["named_bits"]
    assert rr(rep, "md")


def test_shipped_data_flags_172c_172d_and_has_no_key_names():
    d = lib.load()
    assert len(d.oos) == 55 and all(lib.out_of_scope(h, d) for h in d.oos)
    assert cmd.build_report("0x172c1e", data=d).data["out_of_scope"]
    assert cmd.build_report("0x172dxx", data=d).exit_code == 1
