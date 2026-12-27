"""-maeon-board=ID also reaches the assembler, so assembly files take the same option as C."""
import subprocess
import tempfile
from pathlib import Path

import aeon_run as ar
from clang_run import CLANG, needs_clang

pytestmark = needs_clang
MEMFILL = ar.RUNTIME / "memfill.s"
NEW = ["-maeon-board=dell-up2718q"]
OLD = ["-mllvm", "-aeon-board=dell-up2718q"]


def build(args: list[str], name: str = "t.s", text: str | None = None):
    """`clang -c` of `name` (memfill.s by default) in a fresh directory; returns the process and the object bytes (b"" when none)."""
    with tempfile.TemporaryDirectory(prefix="cc_asm_") as t:
        (Path(t) / name).write_text(MEMFILL.read_text() if text is None else text)
        o = Path(t) / "t.o"
        r = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", *args, "-c", name, "-o", str(o)], capture_output=True, text=True, cwd=t)
        return r, o.read_bytes() if o.exists() else b""


def clean(r) -> bool:
    return all(x not in r.stderr for x in ("Stack dump", "PLEASE submit", "fatal error: error in backend"))


def test_assembles_with_the_option_and_equals_the_legacy_spelling():
    new, a = build(NEW)
    old, b = build(OLD)
    assert new.returncode == 0 and new.stderr == "", new.stderr  # no "argument unused" warning
    assert old.returncode == 0, old.stderr
    assert a and a == b


def test_missing_board_is_one_clean_driver_error():
    r, data = build([])
    assert r.returncode == 1 and not data and clean(r), r.stderr
    assert r.stderr.count("needs a board: pass -maeon-board=ID") == 1, r.stderr


def test_unknown_board_is_the_same_clean_error_as_for_c():
    for args in (["-maeon-board=no-such-board"], ["-mllvm", "-aeon-board=no-such-board"]):
        r, data = build(args)
        assert r.returncode == 1 and not data and clean(r), r.stderr
        assert "unknown AEON board 'no-such-board'; known boards:" in r.stderr and "dell-up2718q" in r.stderr, r.stderr


def test_option_wins_over_a_legacy_value():
    r, data = build(["-mllvm", "-aeon-board=no-such-board", *NEW])
    assert r.returncode == 0 and data == build(NEW)[1], r.stderr


def test_preprocessed_assembly_input():
    r, data = build(NEW, "t.S")
    assert r.returncode == 0 and data and r.stderr == "", r.stderr


def test_c_through_the_assembler_with_save_temps():
    r, data = build([*NEW, "-Os", "-save-temps"], "t.c", "int f(int a, int b) { return a * 3 + b; }\n")
    assert r.returncode == 0 and data and r.stderr == "", r.stderr
