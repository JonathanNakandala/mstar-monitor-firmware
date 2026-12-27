"""Compare and branch in one instruction (`-aeon-fuse-branches`, on by default): `bn.beqi`, `bg.blesi`, `bg.beq` and so on, in place of
`bn.sf..` followed by `bn.bf`. The assembler picks a longer form when the target is far away. Checked are the forms chosen, the
behaviour on edge values against a model in Python, far branches, and that llc writes the same bytes with and without the assembler.
"""
import re
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
import aeon_run as ar
import clang_run
from aeon_run import BOARD, LLC, needs_all

M = 0xFFFFFFFF
PREDS = {
    "eq": lambda a, b: a == b, "ne": lambda a, b: a != b,
    "slt": lambda a, b: s(a) < s(b), "sle": lambda a, b: s(a) <= s(b), "sgt": lambda a, b: s(a) > s(b), "sge": lambda a, b: s(a) >= s(b),
    "ult": lambda a, b: a < b, "ule": lambda a, b: a <= b, "ugt": lambda a, b: a > b, "uge": lambda a, b: a >= b,
}
EDGE = [0, 1, 2, 3, 4, 5, 15, 16, 17, M, M - 1, M - 3, M - 4, M - 5, M - 15, M - 16, M - 17, 0x7FFFFFFF, 0x80000000, 0x80000001, 0x1234, 0xFFFF8000]
IMMS = [0, 1, 3, -4, 4, -5, 15, -16, 16, -17, 255, -1]


def s(v):
    return v - (1 << 32) if v >> 31 else v


def tools():
    d = LLC.parent
    return d / "llvm-objdump", d / "llvm-mc"


def compile_to(tmp: Path, ll: str, tag: str, *flags: str, obj: bool = True) -> Path:
    src = tmp / f"{tag}.ll"
    src.write_text(ll)
    out = tmp / (f"{tag}.o" if obj else f"{tag}.s")
    cmd = [LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", *flags, *(["-filetype=obj"] if obj else []), str(src), "-o", str(out)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out


def disasm(o: Path) -> str:
    return subprocess.run([tools()[0], "-d", str(o)], check=True, capture_output=True, text=True).stdout


def text_hex(o: Path) -> str:
    d = subprocess.run([tools()[0], "-s", "-j", ".text", str(o)], check=True, capture_output=True, text=True).stdout
    return "".join(m.group(1).replace(" ", "") for m in (re.match(r"^\s*[0-9a-f]{4,} ((?:[0-9a-f]{2,8} ?)+)", x) for x in d.splitlines()) if m)


def cond_ir(pred: str, imm: int | None) -> str:
    rhs = "%b" if imm is None else str(imm)
    return f"""define i32 @f(i32 %a, i32 %b) nounwind {{
  %c = icmp {pred} i32 %a, {rhs}
  br i1 %c, label %t, label %e
t:
  ret i32 11
e:
  ret i32 22
}}
"""


def model(pred, imm):
    return lambda a, b: 11 if PREDS[pred](a, b if imm is None else imm & M) else 22


@needs_all
@pytest.mark.parametrize("pred", list(PREDS))
def test_register_compare_is_one_branch_and_behaves(pred, tmp_path):
    ir = cond_ir(pred, None)
    o = compile_to(tmp_path, ir, "p")
    d = disasm(o)
    assert re.search(r"bg\.b(eq|ne|les|gts|leu|gtu)\s", d), d
    assert "bn.sf" not in d and "bn.bf" not in d and "bn.bnf" not in d, d
    vecs = [(a, b) for a in EDGE for b in EDGE]
    ar.run_vectors(tmp_path, ir, "f", ["i32", "i32"], "i32", vecs, model(pred, None))


@needs_all
@pytest.mark.parametrize("pred", list(PREDS))
@pytest.mark.parametrize("imm", IMMS)
def test_immediate_compare_forms_and_behaviour(pred, imm, tmp_path):
    ir = cond_ir(pred, imm)
    o = compile_to(tmp_path, ir, "p")
    d = disasm(o)
    # lt, ge, ult and uge against a constant become le, gt, ule and ugt of the constant minus one before the form is chosen; the DAG
    # may fold some (ult 0, ule -1), so only values well inside each range are asserted
    eff = imm - 1 if pred in ("slt", "sge", "ult", "uge") else imm
    cond = re.search(r"b([ng])\.b(eqi|nei|lesi|gtsi|leui|gtui)\s", d)
    if -3 <= eff <= 2 and cond:
        assert cond.group(1) == "n", d
    if (5 <= eff <= 14 or -15 <= eff <= -6) and cond:
        assert cond.group(1) == "g", d
    if -15 <= eff <= 14:
        assert "bn.sf" not in d, d
    vecs = [(a, 0) for a in EDGE + [(imm - 1) & M, imm & M, (imm + 1) & M]]
    ar.run_vectors(tmp_path, ir, "f", ["i32", "i32"], "i32", vecs, model(pred, imm))


def far_ir(pad_words: int, pred: str = "eq", imm: int | None = 5) -> str:
    rhs = "%b" if imm is None else str(imm)
    body = "\n".join(f"  store volatile i32 %a, ptr getelementptr (i32, ptr @buf, i32 {k})" for k in range(pad_words))
    return f"""@buf = global [{pad_words} x i32] zeroinitializer
define i32 @f(i32 %a, i32 %b) nounwind {{
entry:
  %c = icmp {pred} i32 %a, {rhs}
  br i1 %c, label %skip, label %pad, !prof !0
pad:
{body}
  br label %skip
skip:
  %r = phi i32 [0, %entry], [1, %pad]
  ret i32 %r
}}
!0 = !{{!"branch_weights", i32 1, i32 1000}}
"""


@needs_all
@pytest.mark.parametrize("words,imm,expect", [
    (20, 5, r"bg\.beqi"),         # imm 5 is outside bn's -4..3 and the target is near: the 4-byte form
    (20, 3, r"bn\.beqi"),         # small immediate, small distance: 3 bytes
    (150, 3, r"bg\.beqi"),        # bn.beqi reaches 256 bytes only: widened to bg
    (3000, 3, r"bn\.sfeqi"),      # beyond bg's reach (8 KB): the compare plus bf macro
    (3000, None, r"bn\.sfeq\b"),  # register form beyond reach
    (20, None, r"bg\.beq\b"),
])
def test_far_branches_widen_and_still_branch_right(words, imm, expect, tmp_path):
    ir = far_ir(words, "eq", imm)
    o = compile_to(tmp_path, ir, "p")
    assert re.search(expect, disasm(o)), disasm(o)[:3000]
    # the text path reaches the same bytes (the `l.X` pseudo widens the same way)
    sp = compile_to(tmp_path, ir, "t", obj=False)
    mo = tmp_path / "t.o"
    subprocess.run([tools()[1], "-triple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", str(sp), "-o", str(mo)], check=True,
                   capture_output=True, text=True)
    assert text_hex(mo) == text_hex(o)
    rhs = (lambda a, b: b) if imm is None else (lambda a, b: imm)
    vecs = [(5, 5), (3, 3), (4, 5), (6, 3), (M, 0), (0, M)]
    ar.run_vectors(tmp_path, ir, "f", ["i32", "i32"], "i32", vecs, lambda a, b: 0 if a == rhs(a, b) else 1)


@needs_all
@pytest.mark.parametrize("pred", list(PREDS))
@pytest.mark.parametrize("imm", [None, 5, -3])
@pytest.mark.parametrize("words", [20, 150, 3000])
def test_every_condition_widens_in_register_and_immediate_forms(pred, imm, words, tmp_path):
    """Every one of the ten conditions, in the register form and
    with a small and a larger immediate, at a near, a middle and a far distance (past the reach of the 4-byte form): the object
    must assemble (no "fixup value does not fit") and the branch must still go the right way on boundary values."""
    ir = far_ir(words, pred, imm)
    compile_to(tmp_path, ir, "p")
    edge = [0, 1, 2, 3, 4, 5, 6, M, M - 2, M - 3, M - 4, 0x7FFFFFFF, 0x80000000]
    vecs = [(a, b) for a in edge for b in ([5, M, 0x80000000] if imm is None else [0])]
    ar.run_vectors(tmp_path, ir, "f", ["i32", "i32"], "i32", vecs,
                   lambda a, b: 0 if PREDS[pred](a, b if imm is None else imm & M) else 1)


@needs_all
def test_object_and_text_paths_give_the_same_bytes(tmp_path):
    names = ("arith", "branch", "call", "consts", "expand", "i64", "mem", "varargs")
    for ll in [*(HERE / "codegen" / f"{n}.ll" for n in names), ar.RUNTIME_LL]:
        o = tmp_path / f"{ll.stem}.o"
        subprocess.run([LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", str(ll), "-o", str(o)], check=True)
        sfile = tmp_path / f"{ll.stem}.s"
        subprocess.run([LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", str(ll), "-o", str(sfile)], check=True)
        o2 = tmp_path / f"{ll.stem}.2.o"
        subprocess.run([tools()[1], "-triple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", str(sfile), "-o", str(o2)], check=True)
        assert text_hex(o) == text_hex(o2), ll.name


def sizes(tmp: Path, *flags: str) -> dict[str, int]:
    obj = tmp / "memlib.o"
    extra = [x for f in flags for x in ("-mllvm", f)]
    r = clang_run.cc(ar.RUNTIME / "memlib.c", obj, "Os", ["-ffreestanding", "-fno-builtin", *extra])
    assert r.returncode == 0, r.stderr
    return {name: size for name, (_, size) in clang_run.functions(obj).items()}


@needs_all
def test_the_fused_forms_make_the_library_smaller(tmp_path):
    old, new = sizes(tmp_path, "-aeon-fuse-branches=0"), sizes(tmp_path)
    assert set(old) == set(new) >= {"memcpy", "strlen", "strcpy", "memcmp", "memset"}
    assert all(new[k] < old[k] for k in old), (old, new)


@needs_all
def test_no_fused_branch_is_emitted_when_switched_off(tmp_path):
    o = compile_to(tmp_path, cond_ir("slt", None), "p", "-aeon-fuse-branches=0")
    d = disasm(o)
    assert "bn.sfles" in d and "bn.bf" in d or "bn.bnf" in d
    assert not re.search(r"bg\.b(eq|ne|les|gts|leu|gtu)\s", d)
