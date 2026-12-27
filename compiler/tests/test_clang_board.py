"""-maeon-board=ID: which boards clang knows, and a plain error without one. `-mllvm -aeon-board=ID` still works."""
import subprocess
import tempfile
from pathlib import Path

from clang_run import CLANG, needs_clang

pytestmark = needs_clang
SRC = "int f(int a, int b) { return a * 3 + b; }\n"
KNOWN = ["bare-aeon", "dell-up2718q", "ktc-m27p20p", "lg-27gl850", "samsung-odyssey-g5"]


def run(args: list[str], out_obj: Path | None = None):
    with tempfile.TemporaryDirectory(prefix="clang3_") as t:
        (Path(t) / "t.c").write_text(SRC)
        o = Path(t) / "t.o"
        r = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", *args, "-c", "t.c", "-o", str(o)], capture_output=True, text=True, cwd=t)
        data = o.read_bytes() if o.exists() else b""
    return r, data


def clean(r) -> bool:
    return "Stack dump" not in r.stderr and "PLEASE submit" not in r.stderr and "fatal error: error in backend" not in r.stderr


def test_option_compiles_and_equals_the_legacy_spelling():
    new, a = run(["-maeon-board=dell-up2718q", "-Os"])
    old, b = run(["-mllvm", "-aeon-board=dell-up2718q", "-Os"])
    assert new.returncode == 0 and old.returncode == 0, (new.stderr, old.stderr)
    assert a and a == b  # same object bytes: the option only selects the board


def test_option_works_for_every_action_that_needs_a_board():
    for extra in (["-S"], ["-emit-llvm", "-S"], ["-emit-llvm", "-c"]):
        r = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", "-maeon-board=dell-up2718q", "-Os", *extra, "-x", "c", "-", "-o", "/dev/null"],
                           input=SRC, capture_output=True, text=True)
        assert r.returncode == 0, (extra, r.stderr)


def test_missing_board_is_a_clean_driver_error_naming_the_option():
    r, _ = run([])
    assert r.returncode == 1 and "needs a board: pass -maeon-board=ID" in r.stderr and clean(r)


def test_unknown_board_is_a_clean_error_listing_the_known_ids():
    for args in (["-maeon-board=no-such-board"], ["-mllvm", "-aeon-board=no-such-board"]):  # the option and the legacy spelling
        r, _ = run(args)
        assert r.returncode == 1 and "unknown AEON board 'no-such-board'" in r.stderr and clean(r), r.stderr
        assert all(b in r.stderr for b in KNOWN), r.stderr  # the ids come from the backend's board table (one source)


def test_option_wins_over_an_earlier_legacy_value():
    r, data = run(["-mllvm", "-aeon-board=no-such-board", "-maeon-board=dell-up2718q", "-Os"])
    assert r.returncode == 0 and data, r.stderr


def test_syntax_only_needs_no_board_but_an_unknown_one_is_still_refused():
    ok = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", "-fsyntax-only", "-x", "c", "-"], input=SRC, capture_output=True, text=True)
    bad = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", "-maeon-board=zzz", "-fsyntax-only", "-x", "c", "-"], input=SRC, capture_output=True, text=True)
    assert ok.returncode == 0 and bad.returncode == 1 and "unknown AEON board 'zzz'" in bad.stderr
