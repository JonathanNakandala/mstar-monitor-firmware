"""The calling convention, watched by the emulator (`emu bare --abi-check`) while compiled code runs: saved registers, r9 and the stack
pointer come back unchanged, the stack stays 4-aligned, r0 stays zero, and r2 is never used. The trace of the arguments shows that a
64-bit value is not aligned to a register pair and may be split between r8 and the stack.
"""
import random

from aeon_run import compile_obj, link_elf, needs_all, run_vector_doc, runtime_obj

R = random.Random(20261221)

MIXED = """define i64 @f(i32 %a, i64 %b, i32 %c, i64 %d, i32 %e, i64 %g, i32 %h) nounwind {
  %a64 = sext i32 %a to i64
  %c64 = zext i32 %c to i64
  %e64 = sext i32 %e to i64
  %h64 = zext i32 %h to i64
  %s1 = add i64 %a64, %b
  %s2 = sub i64 %s1, %c64
  %s3 = xor i64 %s2, %d
  %s4 = add i64 %s3, %e64
  %s5 = sub i64 %s4, %g
  %s6 = add i64 %s5, %h64
  ret i64 %s6
}"""
MUL = "define i64 @f(i64 %a, i64 %b) nounwind {\n  %r = mul i64 %a, %b\n  ret i64 %r\n}"
DIV = "define i64 @f(i64 %a, i64 %b) nounwind {\n  %r = udiv i64 %a, %b\n  ret i64 %r\n}"
CALLS = """define i32 @f(i32 %x) nounwind {
  %a = call i32 @g(i32 %x)
  %b = call i32 @g(i32 %a)
  %c = add i32 %a, %b
  ret i32 %c
}
define i32 @g(i32 %x) nounwind {
  %r = mul i32 %x, 3
  ret i32 %r
}"""


def monitored(tmp, ir, argtys, vectors):
    out = run_vector_doc(tmp, link_elf(tmp, [compile_obj(tmp, ir, "p"), runtime_obj()]), argtys, vectors, abi=True)
    assert all(v["end"]["reason"] == "park" for v in out["vectors"]), [v["end"] for v in out["vectors"]]
    return out


@needs_all
def test_mixed_arguments_conform_and_the_trace_shows_the_layout(tmp_path):
    vecs = [tuple(R.getrandbits(n) for n in (32, 64, 32, 64, 32, 64, 32)) for _ in range(6)]
    out = monitored(tmp_path, MIXED, ["i32", "i64", "i32", "i64", "i32", "i64", "i32"], vecs)
    for v in out["vectors"]:
        assert v["abi"]["violation_total"] == 0, v["abi"]["violations"]
        rec = v["abi"]["call_records"][0]
        regs = {r["register"] for r in rec["registers_read_before_written"]}
        words = {w["word"] for w in rec["stack_words_read_before_written"]}
        # a=r3, b=r4:r5, c=r6, d=r7:r8, e=sp[0], g=sp[1]:sp[2], h=sp[3]: no pair alignment, every word is read
        assert regs == {"r3", "r4", "r5", "r6", "r7", "r8"} and words == {0, 1, 2, 3}, (regs, words)


@needs_all
def test_calls_helpers_and_nested_functions_conform(tmp_path):
    out = monitored(tmp_path, MUL, ["i64", "i64"], [(R.getrandbits(64), R.getrandbits(64)) for _ in range(8)])
    assert all(v["abi"]["violation_total"] == 0 and v["abi"]["calls"] == 1 and v["abi"]["returns"] == 1 for v in out["vectors"])
    out = monitored(tmp_path, DIV, ["i64", "i64"], [(R.getrandbits(64), R.getrandbits(64) | 1) for _ in range(8)])
    assert all(v["abi"]["violation_total"] == 0 for v in out["vectors"]), out["vectors"][0]["abi"]["violations"]
    out = monitored(tmp_path, CALLS, ["i32"], [(1,), (0xFFFFFFFF,), (12345,)])
    assert all(v["abi"]["violation_total"] == 0 and v["abi"]["open_calls"] == 0 for v in out["vectors"])
