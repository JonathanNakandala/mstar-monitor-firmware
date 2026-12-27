"""Which instructions clang may use on a board without an option, -maeon-allow-unconfirmed=, and plain errors for the rest."""
import subprocess
from pathlib import Path

import gen_td
import pytest

from clang_run import CLANG, needs_clang

pytestmark = needs_clang
ADD = "int add(int a, int b) { return a + b; }\n"
SIGNED_BYTE = "int f(signed char *p) { return p[5000]; }\n"  # bg.lbs: a form without a core tier
CENSUS = ["cooler-master-gp27u", "dough-spectrum-one", "hp-u28", "ktc-m27p20p", "lg-28mq780", "samsung-odyssey-g5"]


def compile_c(tmp_path: Path, source: str, *args: str, suffix: str = "c"):
    src, obj = tmp_path / f"t.{suffix}", tmp_path / "t.o"
    src.write_text(source)
    obj.unlink(missing_ok=True)
    r = subprocess.run([str(CLANG), "--target=aeon", *(["-Os"] if suffix == "c" else []), *args, "-c", str(src), "-o", str(obj)], capture_output=True, text=True)
    return r, obj.read_bytes() if obj.exists() else b""


def plain_error(r, data: bytes) -> bool:
    noise = ("Stack dump", "PLEASE submit", "error in backend", "LLVM ERROR")
    return r.returncode == 1 and not data and "error: " in r.stderr and not any(n in r.stderr for n in noise)


@pytest.mark.parametrize("level", ["-O0", "-Os"])
@pytest.mark.parametrize("source", [ADD, SIGNED_BYTE])
def test_the_common_instructions_need_no_option_and_give_the_reference_code(tmp_path, source, level):
    reference = compile_c(tmp_path, source, "-maeon-board=dell-up2718q", level)[1]
    assert reference
    for board in ["ktc-m27p20p", "aeon-r2-generic"]:
        r, data = compile_c(tmp_path, source, f"-maeon-board={board}", level)
        assert r.returncode == 0 and r.stderr == "", (board, r.stderr)
        assert data == reference, board


def test_a_board_without_a_known_abi_is_refused_with_a_plain_error(tmp_path):
    board = next((b for b in gen_td.board_ids() if b not in gen_td.board_abis()[1]), None)
    if board is None:
        pytest.skip("every board has an ABI now")
    r, data = compile_c(tmp_path, ADD, f"-maeon-board={board}")
    assert plain_error(r, data), r.stderr
    assert f"-maeon-board={board}" in r.stderr and "calling convention" in r.stderr
    r, data = compile_c(tmp_path, "bn.addi r3,r4,5\n", f"-maeon-board={board}", "-maeon-allow-unconfirmed=T3", suffix="s")
    assert r.returncode == 0 and data, r.stderr  # the assembler needs no ABI


@pytest.mark.parametrize("board", CENSUS)
def test_a_census_board_compiles_or_says_that_its_abi_is_not_known(tmp_path, board):
    r, data = compile_c(tmp_path, ADD, f"-maeon-board={board}")
    if r.returncode:
        assert plain_error(r, data) and "calling convention" in r.stderr, r.stderr
    else:
        assert data


def test_a_board_outside_the_census_names_the_clang_option_and_accepts_it(tmp_path):
    r, data = compile_c(tmp_path, ADD, "-maeon-board=bare-aeon")
    assert plain_error(r, data), r.stderr
    assert " -maeon-allow-unconfirmed=T2" in r.stderr and " --allow" not in r.stderr
    r, data = compile_c(tmp_path, ADD, "-maeon-board=bare-aeon", "-maeon-allow-unconfirmed=T2")
    assert plain_error(r, data) and "bt.jr: tier T3 not admitted with -maeon-allow-unconfirmed=T2; -maeon-allow-unconfirmed=T3" in r.stderr
    r, data = compile_c(tmp_path, ADD, "-maeon-board=bare-aeon", "-maeon-allow-unconfirmed=T3")
    assert r.returncode == 0 and data and r.stderr == "", r.stderr
    r, data = compile_c(tmp_path, "bn.addi r3,r4,5\n", "-maeon-board=bare-aeon", "-maeon-allow-unconfirmed=T2", suffix="s")
    assert r.returncode == 0 and data and r.stderr == "", r.stderr  # reaches the assembler too


def test_each_instruction_is_reported_once(tmp_path):
    two = ADD + "int add2(int a, int b) { return a + b; }\n"
    r, data = compile_c(tmp_path, two, "-maeon-board=bare-aeon")
    assert plain_error(r, data) and r.stderr.count("bt.add:") == 1, r.stderr


def test_a_wrong_value_is_refused(tmp_path):
    r, data = compile_c(tmp_path, ADD, "-maeon-board=ktc-m27p20p", "-maeon-allow-unconfirmed=T4")
    assert plain_error(r, data) and "takes T1, T2 or T3" in r.stderr, r.stderr


def test_the_reference_board_keeps_its_own_tiers(tmp_path):
    line = "bg.lhs r4,4(r3)\n"  # common to all firmware, but only T1 on the reference board
    r, data = compile_c(tmp_path, line, "-maeon-board=dell-up2718q", suffix="s")
    assert r.returncode == 1 and not data and "-maeon-allow-unconfirmed=T1" in r.stderr, r.stderr
    assert compile_c(tmp_path, line, "-maeon-board=ktc-m27p20p", suffix="s")[1]
