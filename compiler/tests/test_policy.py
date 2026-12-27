"""Which instructions the assembler accepts on which board: tiers, bans, the forms every firmware has in common, instruction groups that need
an option, and what the messages say. The table of cases is compiler/confidence/flag_spec.json; the Rust crate aeon-confidence reads the
same one.
"""
import json

import aeon_run as ar
import asm_lines
import gen_td
import pytest
import td_model
from assembler import BOARD, NO_POLICY, assemble, disassemble, forms, needs_mc, one, run

pytestmark = needs_mc
SPEC = json.loads((ar.HERE.parent / "confidence/flag_spec.json").read_text())
BOARDS = sorted(p.stem for p in (ar.HERE.parent / "targets/boards").glob("*.json"))
CENSUS_BOARD = "ktc-m27p20p"


@pytest.fixture(scope="module")
def lines() -> dict[str, str]:
    return {f["mnemonic"]: asm_lines.typical_line(f) for f in forms()}


@pytest.fixture(scope="module")
def table() -> list:
    return [f for f in td_model.load_forms() if f.gate_status == "base"]


def core_board() -> str:
    """A board that has neither tiers of its own nor the common forms."""
    own = json.loads(ar.FORMS.read_text())["boards"]
    return next(b for b in BOARDS if b not in {*own, *gen_td.common_boards(own)})


def accepted(names: list[str], lines: dict[str, str], *flags: str) -> set[str]:
    """The mnemonics whose typical line is accepted: one run, the refused lines are read from the errors."""
    r = run(["-filetype=asm", *flags], "".join(lines[n] + "\n" for n in names))
    refused = {int(line.split(":")[1]) - 1 for line in r.stderr.splitlines() if ": error: " in line}
    return {n for i, n in enumerate(names) if i not in refused}


def test_the_table_of_cases(table, lines):
    covered = set()
    for board in (core_board(), BOARD):
        for i, case in enumerate(SPEC["cases"]):
            for f in [f for f in table if (td_model.tier_on(f, board), bool(f.ban)) == (case["tier"], case["banned"])][:2]:
                flags = [f"-aeon-board={board}"]
                flags += [f"-aeon-allow-unconfirmed={case['limit']}"] if case["limit"] else []
                flags += [f"-aeon-allow-banned={f.mnemonic}"] if case["allow_banned"] else []
                assert bool(one(lines[f.mnemonic], *flags)) == case["admit"], (board, case, f.mnemonic)
                covered.add(i)
    assert len(covered) >= 0.6 * len(SPEC["cases"])  # the instruction data has no example of the other cases


def test_a_refusal_names_the_instruction_its_tier_and_the_option(table, lines):
    f = next(f for f in table if f.tier == "T3" and not f.ban)
    _, err = assemble(lines[f.mnemonic] + "\n")
    assert f.mnemonic in err and "T3" in err and "-aeon-allow-unconfirmed=T3" in err, err
    assert one(lines[f.mnemonic], "-aeon-allow-unconfirmed=T3")


def test_a_banned_instruction_must_be_named(table, lines):
    f = next(f for f in table if f.ban and f.tier in ("T2", "T3"))
    _, err = assemble(lines[f.mnemonic] + "\n", "-aeon-allow-unconfirmed=T3")
    assert f"-aeon-allow-banned={f.mnemonic}" in err and f.ban in err, err
    assert one(lines[f.mnemonic], "-aeon-allow-unconfirmed=T3", f"-aeon-allow-banned={f.mnemonic}")


def test_t4_is_always_refused(table, lines):
    f = next(f for f in table if f.tier == "T4")
    out, err = assemble(lines[f.mnemonic] + "\n", f"-aeon-board={core_board()}", "-aeon-allow-unconfirmed=T3")
    assert not out and "T4" in err


def test_the_reference_board_accepts_t0_only(table, lines):
    by = {t: [f.mnemonic for f in table if td_model.tier_on(f, BOARD) == t and not f.ban] for t in ("T0", "T1")}
    assert by["T0"] and by["T1"]
    board = f"-aeon-board={BOARD}"
    assert accepted(by["T0"], lines, board) == set(by["T0"])
    assert accepted(by["T1"], lines, board) == set()
    assert accepted(by["T1"], lines, board, "-aeon-allow-unconfirmed=T1") == set(by["T1"])


@pytest.mark.parametrize("board", [CENSUS_BOARD, "aeon-r2-generic"])
def test_other_boards_accept_the_common_forms(board, table, lines, tmp_path):
    names = [f.mnemonic for f in table]
    assert accepted(names, lines, f"-aeon-board={board}") == {f.mnemonic for f in table if f.common}
    report = tmp_path / "report.json"
    assert one("bg.lbs r4,4(r3)", f"-aeon-board={board}", f"-aeon-confidence-report={report}")
    assert json.loads(report.read_text())["unconfirmed"] == ["bg.lbs common"]


def test_the_common_forms_do_not_change_a_board_with_its_own_tiers(table, lines):
    t1 = [f.mnemonic for f in table if f.common and f.board_tiers[BOARD] == "T1"]
    assert len(t1) == 2 and accepted(t1, lines, f"-aeon-board={BOARD}") == set()
    assert not one("bt.add r3,r4", "-aeon-board=dell-s718ql")  # its firmware is not in the census


def test_the_common_forms_need_a_firmware_in_the_census(monkeypatch):
    boards = gen_td.common_boards([BOARD])
    assert CENSUS_BOARD in boards and "aeon-r2-generic" in boards
    assert not {BOARD, "dell-s718ql", "bare-aeon"} & set(boards)
    left = [b for b in td_model.census_boards() if b != CENSUS_BOARD]
    monkeypatch.setattr(td_model, "census_boards", lambda: left)
    assert CENSUS_BOARD not in gen_td.common_boards([BOARD])


def test_groups_that_need_an_option(lines):
    seen = {}
    for f in forms():
        if f["gate_status"] == "option":
            seen.setdefault(f["gate"], f["mnemonic"])
    assert len(seen) >= 8
    for gate, name in seen.items():
        out, err = assemble(lines[name] + "\n", "-aeon-gates-only")
        assert not out and gate in err, (gate, err)
        assert one(lines[name], "-aeon-gates-only", f"-aeon-gate={gate}"), gate


def test_floating_point_instructions_need_the_float_options():
    fpu = [f for f in td_model.load_forms() if f.gate_status == "not_accepted"]
    assert len(fpu) == 26 and all(f.gate in ("-msingle-float", "-mhard-float") for f in fpu)


def test_the_report_lists_what_was_let_through(table, lines, tmp_path):
    f = next(f for f in table if f.tier == "T3" and not f.ban)
    report = tmp_path / "report.json"
    assert one(lines[f.mnemonic], "-aeon-allow-unconfirmed=T3", f"-aeon-confidence-report={report}")
    assert f"{f.mnemonic} T3" in json.loads(report.read_text())["unconfirmed"]


@pytest.mark.parametrize("flags", [[], ["-aeon-allow-unconfirmed=T3"], ["-aeon-board=no-such-board"]])
def test_a_missing_or_unknown_board_lists_the_boards(flags):
    r = run(["-filetype=asm", *flags], "bn.addi r3,r4,5\n")
    assert r.returncode and "board" in r.stderr and all(b in r.stderr for b in BOARDS), r.stderr


def test_every_board_is_known():
    for b in BOARDS:
        assert one("bn.addi r3,r4,5", f"-aeon-board={b}", "-aeon-allow-unconfirmed=T3"), b


def test_no_board_is_needed_to_disassemble_or_without_the_policy():
    assert one("bn.addi r3,r4,5", NO_POLICY) and one("bn.addi r3,r4,5", "-aeon-gates-only")
    assert disassemble("9c00")[0][1].startswith("bt.addi")
