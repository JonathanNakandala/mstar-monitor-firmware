"""`names transfer --method shingle` on synthetic AEON-shaped byte blobs (no vendor image needed). Real-image checks skip
when the images or listings are absent."""

import json
import random

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.image import shingle
from mstarfw.image import transfer_names as tn
from mstarfw.image.transfer import LABEL_SHIFT
from test_golden import run

runner = CliRunner()
BASE = tn.LABEL_BASE
PROLOGUE = bytes([0x9C, 0x30, 0x0D, 0x21, 0x00])  # addi r1,r1,-N ; sw M(r1),r9


def instr(rnd: random.Random, op: int | None = None) -> bytes:
    first = (rnd.randrange(64) << 2 if op is None else op) | rnd.randrange(4)
    return bytes([first]) + bytes(rnd.randrange(256) for _ in range(shingle.instruction_length(first) - 1))


def make_body(seed: int, n: int = 30, prologue: bool = True) -> bytes:
    rnd = random.Random(seed)
    return (PROLOGUE if prologue else b"") + b"".join(instr(rnd) for _ in range(n))


def relocate(body: bytes, seed: int) -> bytes:
    """The same code with every operand and the low opcode bits re-rolled: the skeleton is unchanged."""
    rnd, out, i = random.Random(seed), bytearray(), 0
    while i < len(body):
        n = shingle.instruction_length(body[i])
        ins = bytearray(body[i:i + n])
        if body[i:i + 5] == PROLOGUE and i == 0:
            out += body[:5]
            i += 5
            continue
        ins[0] = (ins[0] & 0xFC) | rnd.randrange(4)
        for q in range(1, n):
            ins[q] = rnd.randrange(256)
        out += ins
        i += n
    return bytes(out)


def build(bodies: list[bytes], gap: bytes = b"") -> tuple[bytes, list[int]]:
    blob, offs = bytearray(), []
    for b in bodies:
        offs.append(len(blob))
        blob += b + gap
    return bytes(blob), offs


def index_for(bodies, offs, names) -> list[dict]:
    return [{"label": BASE + o, "size": len(b), "name": n, "subsystem": "osd_menu"} for b, o, n in zip(bodies, offs, names)]


@pytest.fixture()
def world():
    bodies = [make_body(s) for s in range(1, 9)]
    src, offs = build(bodies)
    order = [4, 5, 6, 7, 0, 1, 2, 3]  # the target keeps the functions in another order, relocated
    tgt, toffs = build([relocate(bodies[i], 100 + i) for i in order], gap=bytes(3))
    names = [f"fn_{i}" for i in range(8)]
    return src, tgt, index_for(bodies, offs, names), {names[i]: toffs[k] for k, i in enumerate(order)}


def test_prologue_recogniser():
    assert tn.has_prologue(PROLOGUE + bytes(8), 0)
    assert tn.has_prologue(bytes([0x1C, 0x21, 0x80, 0xED, 0x21, 0x00, 0x04]) + bytes(4), 0)
    assert not tn.has_prologue(bytes([0x9C, 0x30, 0x0D, 0x22, 0x00]) + bytes(8), 0)
    assert not tn.has_prologue(bytes(8), 0)


def test_relocated_functions_match_high(world):
    src, tgt, rows, want = world
    ms = tn.match_shingles(src, rows, tgt)
    assert len(ms) == 8
    for r in rows:
        m = ms[r["label"]]
        assert m.other_start - LABEL_SHIFT - BASE == want[r["name"]], r["name"]
        assert m.coverage == 1.0 and m.confidence == "high" and m.dst_prologue
    props = tn.propose_shingle(rows, ms)
    assert {p.status for p in props} == {"proposed"} and not tn.review_rows(props)


def test_changed_function_goes_to_review(world):
    src, tgt, rows, want = world
    rnd = random.Random(9)
    body = bytearray(tgt[want["fn_0"]:want["fn_0"] + len(make_body(1))])
    i = 5
    while i < len(body):  # re-roll the opcodes of every third instruction: related code, not the same code
        if (i // 3) % 3 == 0:
            body[i] = rnd.randrange(64) << 2
        i += shingle.instruction_length(body[i])
    t2 = tgt[:want["fn_0"]] + bytes(body) + tgt[want["fn_0"] + len(body):]
    ms = tn.match_shingles(src, rows, t2)
    m = ms.get(rows[0]["label"])
    if m is not None:
        assert m.confidence != "high"
    props = tn.propose_shingle(rows, ms)
    st = {p.func.name: p.status for p in props}
    assert st.get("fn_0", "review") in ("review", "below-threshold")
    assert all(s == "proposed" for n, s in st.items() if n != "fn_0")


def test_absent_function_is_not_proposed(world):
    src, tgt, rows, want = world
    other = build([make_body(s) for s in range(50, 58)])[0]
    props = tn.propose_shingle(rows, tn.match_shingles(src, rows, other))
    assert all(p.status != "proposed" for p in props)


def test_default_names_and_small_functions_skipped():
    body = make_body(3, n=4)
    src, offs = build([body, make_body(4)])
    rows = index_for([body, make_body(4)], offs, ["tiny", "FUN_00200100"])
    ms = tn.match_shingles(src, rows, src)
    assert rows[0]["label"] not in ms  # under MIN_INSTR
    assert tn.propose_shingle(rows, ms) == []  # a default name is not carried


def test_stage_table_read(tmp_path):
    p = tmp_path / "stage.tsv"
    p.write_text("stage\tflash_addr\tram_addr\tsize\tname\tconfidence\tcurrent_name\tnotes\n"
                 "1\t0x02000\t-\t66\tstack_backtrace_dump\tC\tFUN_00000000\t\n2\t0x00100\t-\t40\tstage2_fn\tI\tFUN_1\t\n")
    assert [r["name"] for r in tn.read_index(p)] == ["stack_backtrace_dump", "stage2_fn"]
    r = tn.read_index(p, stage=1)
    assert len(r) == 1 and r[0]["label"] == BASE + 0x2000 and r[0]["evidence"] == "C" and r[0]["subsystem"] == "stage1"


def cli(world, tmp_path, *extra):
    src, tgt, rows, _ = world
    (tmp_path / "s.raw").write_bytes(src)
    (tmp_path / "t.raw").write_bytes(tgt)
    (tmp_path / "idx.tsv").write_text("address\tsize\tname\tsubsystem\n" + "".join(
        f"0x{r['label']:08x}\t{r['size']}\t{r['name']}\t{r['subsystem']}\n" for r in rows))
    return ["names", "transfer", "--from", tmp_path / "s.raw", "--to", tmp_path / "t.raw", "--index", tmp_path / "idx.tsv",
            "--method", "shingle", "--from-raw", tmp_path / "s.raw", "--to-raw", tmp_path / "t.raw", "--no-color", *extra]


@pytest.mark.parametrize("fmt", ["text", "json", "md", "html"])
def test_formats(world, tmp_path, fmt):
    r = runner.invoke(app, [str(a) for a in cli(world, tmp_path, "--format", fmt)])
    assert r.exit_code == 0, r.output
    if fmt == "json":
        d = json.loads(r.stdout)["data"]
        assert d["method"].startswith("shingle") and d["by_status"] == {"proposed": 8}
    else:
        assert "shingle" in r.stdout


def test_review_table_in_report(world, tmp_path):
    src, tgt, rows, want = world
    rows = rows[:3] + [dict(rows[3], size=rows[3]["size"], name="fn_missing")]
    # fn_missing points at a source function whose body is replaced in the target by unrelated code
    world = (src, build([make_body(60 + i) for i in range(8)])[0], rows, want)
    r = runner.invoke(app, [str(a) for a in cli(world, tmp_path, "--format", "json")])
    d = json.loads(r.stdout)["data"]
    assert d["by_status"].get("proposed", 0) == 0
    assert "proposed" not in {x["status"] for x in d.get("review", [])}


def test_proposal_tsv_never_overwritten(world, tmp_path):
    out = tmp_path / "p.tsv"
    assert runner.invoke(app, [str(a) for a in cli(world, tmp_path, "--tsv", out)]).exit_code == 0
    assert "fn_0" in out.read_text()
    assert runner.invoke(app, [str(a) for a in cli(world, tmp_path, "--tsv", out)]).exit_code != 0


def test_golden(golden, world, tmp_path):
    golden.compare("names-shingle/synthetic", run(cli(world, tmp_path, "--tsv", tmp_path / "p.tsv")))
    golden.compare("names-shingle/synthetic-tsv", (tmp_path / "p.tsv").read_text())
    golden.assert_ok()
