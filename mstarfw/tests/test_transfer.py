"""Cross-firmware name transfer: the matcher, the proposal and collision logic, and the command."""

import csv
import json
import random

import pytest
from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.core.errors import MstarfwError
from mstarfw.image import transfer_names as tn
from mstarfw.image.model import FirmwareImage
from mstarfw.image.transfer import (
    LABEL_SHIFT,
    Func,
    Listing,
    Match,
    confidence,
    transfer_matches,
)
from mstarfw.report import validate

runner = CliRunner()
PALETTE = ["movhi r3,0x48", "addi r1,-0xc", "sw 0x4(r1),r9", "lwz r3,0x10(r4)", "add r3,r4", "lbz r5,0x0(r3)", "ori r3,r3,0x36e8",
           "slli r3,r3,0x3", "movi r6,0x7", "and r3,r4", "sb 0x1(r3),r5", "extbz r3,r3", "sub r4,r3", "or r5,r6"]


def make_listing(funcs: list[list[str]], base: int, jal_to: int = 0x204000, vary: int = 0) -> tuple[list[str], list[int]]:
    """Listing lines for functions placed one after another; returns the lines and each function's start address.
    `vary` changes the masked parts (call targets, large immediates) the way a relocation does."""
    lines, starts, pc = [], [], base
    for body in funcs:
        starts.append(pc)
        for ins in body:
            ins = ins.replace("JAL", f"jal {jal_to + vary:x}").replace("BIG", f"0x{0x1234 + vary:x}")
            lines.append(f"{pc:x}: bn.{ins.split()[0]:<9}{' '.join(ins.split()[1:])}")
            pc += 3
        lines.append(f"{pc:x}: bt.jr      r9")
        pc += 2
    return lines, starts


def make_funcs(n: int, seed: int = 1, length: int = 40) -> list[list[str]]:
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        body = [rnd.choice(PALETTE) for _ in range(length)]
        body[5], body[20] = "JAL", "movhi r7,BIG"
        out.append(body)
    return out


def read_tsv(path) -> list[dict]:
    return list(csv.DictReader(path.read_text().splitlines(), delimiter="\t"))


def index_rows(starts: list[int], sizes: list[int], names: list[str]) -> list[dict]:
    return [{"label": s - LABEL_SHIFT, "size": z, "name": nm, "subsystem": "osd_menu"} for s, z, nm in zip(starts, sizes, names)]


@pytest.fixture()
def pair():
    funcs = make_funcs(8)
    src_lines, src_starts = make_listing(funcs, 0x204000)
    other = funcs[4:] + funcs[:4]  # same code, other order and a relocation (masked parts differ)
    dst_lines, dst_starts = make_listing(other, 0x300000, jal_to=0x310000, vary=0x100)
    sizes = [len(b) * 3 + 2 for b in funcs]
    names = [f"name_{i}" for i in range(8)]
    rows = index_rows(src_starts, sizes, names)
    return Listing(src_lines), Listing(dst_lines), rows, dst_starts, names


# ---- matcher ------------------------------------------------------------------------------------------------

def test_relocation_masked_match_finds_every_moved_function(pair):
    src, dst, rows, dst_starts, names = pair
    res = tn.match_listings(src, rows, dst)
    assert len(res) == 8
    expect = {rows[i]["label"]: dst_starts[(i + 4) % 8] for i in range(8)}
    assert {k: m.other_start for k, m in res.items()} == expect
    assert all(m.coverage >= 0.95 and m.confidence == "high" and m.method == "vote" for m in res.values())


def test_a_rewritten_function_does_not_match_with_high_coverage(pair):
    src, _dst, rows, _starts, _names = pair
    funcs = make_funcs(8)
    rnd = random.Random(99)
    funcs[0] = [rnd.choice(PALETTE) for _ in funcs[0]]  # function 0 rewritten in the target
    lines, _ = make_listing(funcs, 0x300000, jal_to=0x310000, vary=0x100)
    res = tn.match_listings(src, rows, Listing(lines))
    assert len(res) >= 7 and (rows[0]["label"] not in res or res[rows[0]["label"]].coverage < 0.6)


def test_a_listing_with_no_functions_matches_nothing(pair):
    src, _dst, rows, _s, _n = pair
    assert tn.match_listings(src, rows, Listing(["300000: bt.jr      r9"] * 3)) == {}


def test_thunks_and_hdcp_are_not_compared(pair):
    src, dst, rows, _s, _n = pair
    rows[1]["name"] = "thunk_x"
    rows[2]["subsystem"] = "hdcp"
    assert {f.label for f in tn.comparable(rows)} == {r["label"] for i, r in enumerate(rows) if i not in (1, 2)}
    assert len(tn.match_listings(src, rows, dst)) == 6


def test_listing_parser_drops_nops_and_prefixes():
    lst = Listing(["10: bt.nop", "13: bn.addi    r1,-0xc", "16: bg.jal     2040", "bad line", "19: bt.jr      r9"])
    assert lst.addr == [0x13, 0x16, 0x19] and lst.mn == ["addi", "jal", "jr"] and lst.ops[0] == ["r1", "-0xc"]
    assert lst.index_of(0x16) == 1 and lst.index_of(0x17) is None


def test_confidence_classes():
    m = Match(1, 0x1000, 0, 0, 20, 20, 0.9, 5, 0, True, "vote")
    assert confidence(m) == "high"
    assert confidence(Match(1, 0, 0, 0, 20, 20, 0.7, 5, 0, True, "vote")) == "medium"
    assert confidence(Match(1, 0, 0, 0, 8, 8, 0.4, 5, 0, False, "vote")) == "low"
    assert confidence(Match(1, 0, 0, 0, 8, 8, 0.9, 5, 0, True, "callsite")) == "context"
    assert confidence(Match(1, 0, 0, 0, 8, 8, 0.9, 5, 0, True, "callgraph")) == "medium"
    assert confidence(Match(1, 0, 0, 0, 8, 8, 0.9, 20, 0, True, "bytes")) == "high"


def test_call_graph_pass_adds_a_callee_the_vote_missed():
    callee = ["lwz r3,0x10(r4)", "add r3,r4", "sub r4,r3", "or r5,r6", "movi r6,0x7", "and r3,r4"]
    callers = [[PALETTE[(i + j) % 14] for j in range(30)] + ["JAL"] for i in range(3)]
    src_funcs = [c[:-1] + ["jal 205000"] for c in callers] + [callee]
    dst_funcs = [c[:-1] + ["jal 305000"] for c in callers] + [callee]
    sl, ss = make_listing(src_funcs, 0x204000)
    dl, ds = make_listing(dst_funcs, 0x300000)
    # fix the call targets so they point at the real callee starts
    sl = [l.replace("jal 205000", f"jal {ss[3]:x}") for l in sl]
    dl = [l.replace("jal 305000", f"jal {ds[3]:x}") for l in dl]
    fns = [Func(s - LABEL_SHIFT, 3 * len(b) + 2, f"f{i}") for i, (s, b) in enumerate(zip(ss, src_funcs))]
    res = transfer_matches(Listing(sl), fns, Listing(dl))
    assert fns[3].label in res and res[fns[3].label].other_start == ds[3]


# ---- proposals and collisions -------------------------------------------------------------------------------

def mk(label, other_label, name, cov=0.9, size=40, method="vote", unique=True, n=30):
    m = Match(label, other_label + LABEL_SHIFT, 0, 0, n, n, cov, 6, 0, unique, method)
    return m, {"label": label, "size": size, "name": name, "subsystem": "osd_menu"}


def run(specs, **kw):
    ms, rows = zip(*specs)
    matches = {m.label: m for m in ms}
    return tn.propose(list(rows), matches, **kw)


def statuses(rows):
    return {r.func.name: r.status for r in rows}


def test_clean_proposals_pass():
    rows = run([mk(0x1000, 0x5000, "alpha"), mk(0x2000, 0x6000, "beta")])
    assert statuses(rows) == {"alpha": "proposed", "beta": "proposed"} and all(r.collisions == [] and r.as_list()[10] == "[I]" for r in rows)


def test_default_names_are_not_transferred_unless_asked():
    specs = [mk(0x1000, 0x5000, "FUN_00201000"), mk(0x2000, 0x6000, "beta")]
    assert statuses(run(specs)) == {"beta": "proposed"}
    assert statuses(run(specs, include_default_names=True)) == {"FUN_00201000": "proposed", "beta": "proposed"}


def test_thresholds_gate_the_rows():
    specs = [mk(0x1000, 0x5000, "weak", cov=0.4, n=8, unique=False), mk(0x2000, 0x6000, "ok", cov=0.7)]
    assert statuses(run(specs)) == {"weak": "below-threshold", "ok": "proposed"}
    assert statuses(run(specs, min_score=0.3, min_confidence="low")) == {"weak": "proposed", "ok": "proposed"}
    assert statuses(run(specs, min_score=0.8)) == {"weak": "below-threshold", "ok": "below-threshold"}
    assert statuses(run(specs, min_confidence="high")) == {"weak": "below-threshold", "ok": "below-threshold"}


def test_overlapping_targets_collide():
    rows = run([mk(0x1000, 0x5000, "alpha", size=64), mk(0x2000, 0x5020, "beta", size=64)])
    assert statuses(rows) == {"alpha": "collision", "beta": "collision"} and rows[0].collisions[0].startswith("target-overlap:")


def test_reused_name_collides():
    rows = run([mk(0x1000, 0x5000, "dup"), mk(0x2000, 0x6000, "dup")])
    assert statuses(rows) == {"dup": "collision"} and rows[0].collisions[0].startswith("name-reused:")


def test_target_index_conflicts_and_agreement():
    tidx = [{"label": 0x5000, "name": "other_name"}, {"label": 0x6000, "name": "FUN_00206000"}, {"label": 0x7000, "name": "gamma"},
            {"label": 0x8000, "name": "delta"}]
    rows = run([mk(0x1000, 0x5000, "alpha"), mk(0x2000, 0x6000, "beta"), mk(0x3000, 0x9000, "gamma"), mk(0x4000, 0x8000, "delta")], target_index=tidx)
    st = {r.func.name: (r.status, r.collisions) for r in rows}
    assert st["alpha"] == ("collision", ["target-name:other_name"])  # target already named differently
    assert st["beta"] == ("proposed", [])  # a default name at the target is exactly what a proposal replaces
    assert st["gamma"] == ("collision", ["name-in-target:0x00007000"])
    assert st["delta"][0] == "agrees"


def test_tsv_is_new_file_only_and_has_evidence_and_scores(tmp_path):
    rows = run([mk(0x1000, 0x5000, "alpha"), mk(0x2000, 0x6000, "weak", cov=0.3, n=5, unique=False)])
    p = tmp_path / "p.tsv"
    assert tn.write_tsv(rows, p) == 1
    got = list(read_tsv(p))
    assert list(got[0]) == tn.COLUMNS and got[0]["evidence"] == "[I]" and got[0]["score"] == "0.9" and got[0]["target_label"] == "0x00005000"
    with pytest.raises(MstarfwError):
        tn.write_tsv(rows, p)
    q = tmp_path / "q.tsv"
    assert tn.write_tsv(rows, q, include_rejected=True) == 2


def test_read_index_needs_columns(tmp_path):
    bad = tmp_path / "b.tsv"
    bad.write_text("x\ty\n1\t2\n")
    with pytest.raises(MstarfwError):
        tn.read_index(bad)
    with pytest.raises(MstarfwError):
        tn.read_index(tmp_path / "missing.tsv")


# ---- the command --------------------------------------------------------------------------------------------

@pytest.fixture()
def cli_files(tmp_path, pair):
    src, dst, rows, dst_starts, names = pair
    funcs = make_funcs(8)
    sl, ss = make_listing(funcs, 0x204000)
    dl, ds = make_listing(funcs[4:] + funcs[:4], 0x300000, jal_to=0x310000, vary=0x100)
    (tmp_path / "src.lst").write_text("\n".join(sl) + "\n")
    (tmp_path / "dst.lst").write_text("\n".join(dl) + "\n")
    idx = tmp_path / "index.tsv"
    idx.write_text("address\tsize\tname\tsubsystem\n" + "".join(f"0x{r['label']:08x}\t{r['size']}\t{r['name']}\t{r['subsystem']}\n" for r in rows))
    img = tmp_path / "fw.bin"
    img.write_bytes(synthetic.build_image())
    return tmp_path, img, idx


def invoke(*args):
    return runner.invoke(app, ["names", "transfer", *map(str, args)])


def test_command_listing_mode_writes_a_proposal_tsv(cli_files):
    d, img, idx = cli_files
    r = invoke("--from", img, "--index", idx, "--to", img, "--from-listing", d / "src.lst", "--to-listing", d / "dst.lst", "--tsv", d / "p.tsv")
    assert r.exit_code == 0, r.output
    rows = list(read_tsv(d / "p.tsv"))
    assert len(rows) == 8 and {x["status"] for x in rows} == {"proposed"} and {x["evidence"] for x in rows} == {"[I]"}
    assert "never" in r.stdout.lower() or "Nothing is merged" in r.stdout
    again = invoke("--from", img, "--index", idx, "--to", img, "--from-listing", d / "src.lst", "--to-listing", d / "dst.lst", "--tsv", d / "p.tsv")
    assert again.exit_code == 3 and "never overwritten" in again.stderr
    assert idx.read_text().startswith("address") and "name_0" in idx.read_text()  # the source index is untouched


def test_command_json_validates_and_reports_collisions(cli_files):
    d, img, idx = cli_files
    tidx = d / "to_index.tsv"
    tidx.write_text("address\tsize\tname\tsubsystem\n0x002fc7fe\t10\tsomething_else\tx\n")
    base = ["--from", img, "--index", idx, "--to", img, "--from-listing", d / "src.lst", "--to-listing", d / "dst.lst"]
    doc = json.loads(invoke(*base, "--json").stdout)
    assert validate(doc) == [] and doc["data"]["matched"] == 8 and doc["data"]["by_status"] == {"proposed": 8}
    first = doc["data"]["rows"][0]["target_label"]
    tidx.write_text(f"address\tsize\tname\tsubsystem\n{first}\t10\tsomething_else\tx\n")
    r = invoke(*base, "--to-index", tidx, "--json")
    doc = json.loads(r.stdout)
    assert r.exit_code == 1 and doc["data"]["by_status"] == {"collision": 1, "proposed": 7}


def test_command_byte_window_mode_on_identical_images(tmp_path):
    img = tmp_path / "fw.bin"
    img.write_bytes(synthetic.build_image(app_size=20000))
    content = FirmwareImage.parse(img.read_bytes()).app.content
    rows = "".join(f"0x{0x200000 + o:08x}\t{256}\tfn_{o:x}\tx\n" for o in range(0x100, 0x3000, 0x400))
    idx = tmp_path / "i.tsv"
    idx.write_text("address\tsize\tname\tsubsystem\n" + rows)
    assert len(content) >= 0x3000
    r = invoke("--from", img, "--index", idx, "--to", img, "--json")
    doc = json.loads(r.stdout)
    assert doc["data"]["matched"] >= 5 and "byte-window" in doc["data"]["method"]
    assert all(x["target_label"] == x["source_label"] for x in doc["data"]["rows"] if x["status"] != "below-threshold")


def test_command_argument_errors(cli_files):
    d, img, idx = cli_files
    assert invoke("--from", img, "--index", idx, "--to", img, "--from-listing", d / "src.lst").exit_code == 2
    assert invoke("--from", img, "--index", idx, "--to", img, "--min-confidence", "best").exit_code == 2
    assert invoke("--from", img, "--index", d / "nope.tsv", "--to", img).exit_code == 3
