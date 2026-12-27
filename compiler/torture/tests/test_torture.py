"""Tests of the runner with our own small programs. The first half needs no tools."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import toolchain as tc  # noqa: E402
import torture  # noqa: E402

PROGRAMS = HERE / "programs"


def results(**tests):
    return {name: {"Os": {"outcome": outcome, "detail": ""}} for name, outcome in tests.items()}


def known(tmp_path, text):
    path = tmp_path / "known.txt"
    path.write_text(text)
    return torture.read_known(path)


def test_known_failures(tmp_path):
    entries = known(tmp_path, "# comment\n\na * wrong-answer why\nb* O0,O2 link-error why\nc Os compiler-crash why\nd Os timeout why\n")
    new, fixed = torture.judge(results(a=tc.WRONG, b1=tc.LINK, c=tc.PASS, d=tc.WRONG, e=tc.PASS, f=tc.NOT_APPLICABLE), entries)
    assert [n[0] for n in new] == ["b1", "d"]      # b1: listed for other levels; d: fails in another way
    assert [n[0] for n in fixed] == ["c"]


def test_bad_known_file(tmp_path):
    for line in ("a * wrong-answer", "a * pass why"):
        with pytest.raises(tc.ToolError):
            known(tmp_path, line)


def test_shipped_known_failures_have_reasons():
    entries = torture.read_known(HERE.parent / "known_failures.txt")
    assert entries and all(len(e[3]) > 10 for e in entries)


def test_compare(tmp_path, capsys):
    for name, tests in (("old", results(a=tc.PASS, b=tc.WRONG, c=tc.LINK, d=tc.PASS)),
                        ("new", results(a=tc.WRONG, b=tc.PASS, c=tc.CRASH, e=tc.PASS))):
        (tmp_path / name).write_text(json.dumps({"schema": torture.SCHEMA, "tests": tests}))
    assert torture.main(["compare", str(tmp_path / "old"), str(tmp_path / "new")]) == 1
    out = capsys.readouterr().out
    assert "No longer pass: 1\n  a -Os: pass -> wrong-answer" in out and "Pass now: 1" in out and "Compared: 3" in out
    assert torture.main(["compare", str(tmp_path / "old"), str(tmp_path / "old")]) == 0
    (tmp_path / "bad").write_text("{}")
    assert torture.main(["compare", str(tmp_path / "bad"), str(tmp_path / "old")]) == 2


def test_error_text():
    assert tc.first_error("/a/b/c.c:3:1: error: no\nx") == "no"
    assert tc.first_error("why\nUNREACHABLE executed at /a/b.cpp:1!\n") == "why (UNREACHABLE)"
    assert tc.first_error("x.c:1: fatal error: '../y/z.h' file not found") == "'../y/z.h' file not found"
    assert tc.first_error("") == "no message"


def test_setup_without_network(tmp_path):
    where = tmp_path / "gcc"
    cmd = ["sh", HERE.parent / "setup.sh", "--dir", where, "--url", (tmp_path / "nothing").as_uri()]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 1 and "No network?" in r.stderr and not where.exists()


# ---- with the compiler and the emulator ----

ARGS = torture.arguments(["run"])
have_tools = all(Path(p).exists() for p in (Path(ARGS.llvm) / "clang", Path(ARGS.llvm) / "ld.lld", ARGS.emu))
needs_tools = pytest.mark.skipif(not have_tools, reason="set AEON_LLVM_BIN and EMU_BIN")

EXPECTED = {
    "answer_right": (tc.PASS, ""),
    "answer_abort": (tc.WRONG, "abort"),
    "answer_code": (tc.WRONG, "exit code 3"),
    "endless": (tc.TIMEOUT, "not finished after 1000000 instructions"),
    "fault": (tc.WRONG, "fault: "),
    "gcc_builtin": (tc.REFUSED, "clang has no __builtin_no_such_thing"),
    "level": (tc.PASS, ""),
    "missing_function": (tc.LINK, "missing: not_in_our_runtime"),
    "missing_header": (tc.NOT_APPLICABLE, "needs <no_such_header.h>"),
    "needs_c23": (tc.PASS, ""),
    "refused": (tc.REFUSED, "use of undeclared identifier"),
    "skipped": (tc.NOT_APPLICABLE, "GCC runs it only on"),
}


@needs_tools
def test_every_outcome(tmp_path):
    out = tmp_path / "r.json"
    code = torture.main(["run", "--tests", str(PROGRAMS), "--no-known", "--max-insns", "1000000", "--json", str(out)])
    assert code == 1
    tests = json.loads(out.read_text())["tests"]
    assert set(tests) == set(EXPECTED) == {p.stem for p in PROGRAMS.glob("*.c")}
    for name, (outcome, detail) in EXPECTED.items():
        for level in ("O0", "Os", "O2"):
            r = tests[name][level]
            assert r["outcome"] == outcome and r["detail"].startswith(detail), (name, level, r)


@needs_tools
def test_filter_keep_and_status(tmp_path, capsys):
    run = ["run", "--tests", str(PROGRAMS), "--no-known", "--levels", "Os"]
    assert torture.main([*run, "answer_right.c", "--keep", str(tmp_path)]) == 0
    assert (tmp_path / "answer_right.Os.elf").read_bytes()[:4] == b"\x7fELF"
    assert torture.main([*run, "no_such_test"]) == 2
    listed = tmp_path / "known.txt"
    listed.write_text("answer_code * wrong-answer our own example\n")
    assert torture.main([*run[:3], "--levels", "Os", "--known", str(listed), "answer_*"]) == 1    # answer_abort is new
    assert "answer_abort Os wrong-answer abort" in capsys.readouterr().out
    assert torture.main([*run[:3], "--levels", "Os", "--known", str(listed), "answer_code"]) == 0


@needs_tools
def test_runtime_multiplies(tmp_path):
    """The 64-bit multiply of the runtime must not have been turned into a call to itself."""
    (tmp_path / "mul.c").write_text(
        "volatile unsigned long long a = 0x123456789ull, b = 1000003;\n"
        "int main(void) { return a * b != 0x123456789ull * 1000003; }\n")
    assert torture.main(["run", "--tests", str(tmp_path), "--no-known"]) == 0
