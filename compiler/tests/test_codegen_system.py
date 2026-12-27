"""Whole small programs from llc through the linker to `emu bare`, and the limit on the size of a function.

Each case is a function plus a `_start` that calls it with fixed arguments and passes the result to the emulator's exit port. The exit
code must be the value computed here in Python.
"""
import json
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
MASK = 0xFFFFFFFF


from aeon_run import BOARD, EMU, EXIT_PORT, LD_SCRIPT, LLC, LLD, RUNTIME_LL, needs_all


def build_and_run(tmp: Path, ir: str) -> dict:
    (tmp / "p.ll").write_text(ir)
    (tmp / "p.ld").write_text(LD_SCRIPT)
    subprocess.run([LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", "p.ll", "-o", "p.o"], cwd=tmp, check=True)
    # the runtime (helper calls such as the multiply high word) is always linked: unused functions cost nothing here
    subprocess.run([LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", "-filetype=obj", str(RUNTIME_LL), "-o", "rt.o"], cwd=tmp, check=True)
    subprocess.run([LLD, "-flavor", "gnu", "-m", "aeonelf", "-nostdlib", "-T", "p.ld", "-o", "p.elf", "p.o", "rt.o"], cwd=tmp, check=True)
    r = subprocess.run([EMU, "bare", "p.elf", "--json"], cwd=tmp, capture_output=True, text=True)
    return json.loads(r.stdout)


def program(func: str, args: list[int], name: str = "f") -> str:
    call = ", ".join(f"i32 {a}" for a in args)
    return f"""{func}
define void @_start() nounwind {{
  %r = call i32 @{name}({call})
  store volatile i32 %r, ptr inttoptr (i32 {EXIT_PORT} to ptr)
  ret void
}}
"""


def s32(x):
    x &= MASK
    return x - (1 << 32) if x >> 31 else x


CASES = {
    "arith": ("""define i32 @f(i32 %a, i32 %b) nounwind {
  %1 = sub i32 %a, %b
  %2 = and i32 %1, %a
  %3 = or i32 %2, %b
  %4 = xor i32 %3, 255
  %5 = shl i32 %4, 3
  %6 = lshr i32 %5, %b
  %7 = ashr i32 %6, 2
  %8 = mul i32 %7, %a
  %9 = add i32 %8, 100
  ret i32 %9
}""", [1234567, 5],
              lambda a, b: ((((((((((a - b) & a) | b) ^ 255) << 3) & MASK) >> b) >> 2) * a) + 100) & MASK),
    "consts": ("""define i32 @f(i32 %x) nounwind {
  %1 = add i32 %x, 70000
  %2 = xor i32 %1, 305419896
  %3 = add i32 %2, 65536
  %4 = add i32 %3, -300
  ret i32 %4
}""", [17], lambda x: ((((x + 70000) ^ 305419896) + 65536) - 300) & MASK),
    "select": ("""define i32 @f(i32 %a, i32 %b) nounwind {
  %c = icmp slt i32 %a, %b
  %d = icmp ugt i32 %a, 10
  %s = select i1 %c, i32 %a, i32 %b
  %t = select i1 %d, i32 %s, i32 1000
  ret i32 %t
}""", [-5 & MASK, 7], lambda a, b: (a if s32(a) < s32(b) else b) if a > 10 else 1000),
    "udiv_srem": ("""define i32 @f(i32 %a, i32 %b) nounwind {
  %q = udiv i32 %a, %b
  %r = srem i32 %a, 7
  %s = add i32 %q, %r
  ret i32 %s
}""", [1000003, 11], lambda a, b: (a // b + (a % 7)) & MASK),
    "mulhi": ("""define i32 @f(i32 %a, i32 %b) nounwind {
  %x = zext i32 %a to i64
  %y = zext i32 %b to i64
  %m = mul i64 %x, %y
  %h = lshr i64 %m, 32
  %t = trunc i64 %h to i32
  ret i32 %t
}""", [0xDEADBEEF, 0x12345678], lambda a, b: (a * b) >> 32),
    "many_args": ("""define i32 @g(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e, i32 %f, i32 %g, i32 %h) nounwind {
  %1 = mul i32 %a, 1
  %2 = mul i32 %b, 2
  %3 = mul i32 %c, 3
  %4 = mul i32 %d, 4
  %5 = mul i32 %e, 5
  %6 = mul i32 %f, 6
  %7 = mul i32 %g, 7
  %8 = mul i32 %h, 8
  %s1 = add i32 %1, %2
  %s2 = add i32 %s1, %3
  %s3 = add i32 %s2, %4
  %s4 = add i32 %s3, %5
  %s5 = add i32 %s4, %6
  %s6 = add i32 %s5, %7
  %s7 = add i32 %s6, %8
  ret i32 %s7
}
define i32 @f(i32 %x) nounwind {
  %r = call i32 @g(i32 %x, i32 2, i32 3, i32 4, i32 5, i32 6, i32 7, i32 8)
  %s = add i32 %r, 1
  ret i32 %s
}""", [10], lambda x: x + 2 * 2 + 3 * 3 + 4 * 4 + 5 * 5 + 6 * 6 + 7 * 7 + 8 * 8 + 1),
    "loop_mem": ("""@tab = global [4 x i32] [i32 3, i32 5, i32 7, i32 11]
define i32 @f(i32 %n) nounwind {
entry:
  br label %l
l:
  %i = phi i32 [0, %entry], [%i2, %l]
  %acc = phi i32 [0, %entry], [%a2, %l]
  %q = getelementptr i32, ptr @tab, i32 %i
  %v = load i32, ptr %q
  %a2 = add i32 %acc, %v
  %i2 = add i32 %i, 1
  %c = icmp ult i32 %i2, %n
  br i1 %c, label %l, label %x
x:
  store i32 %a2, ptr @tab
  %w = load i32, ptr @tab
  ret i32 %w
}""", [4], lambda n: 26),
    "narrow": ("""define zeroext i8 @h(i8 %x, i16 signext %y) nounwind {
  %a = add i8 %x, 1
  ret i8 %a
}
define i32 @f(i32 %v) nounwind {
  %t = trunc i32 %v to i8
  %r = call zeroext i8 @h(i8 %t, i16 -3)
  %z = zext i8 %r to i32
  ret i32 %z
}""", [0x1FF], lambda v: ((v & 0xFF) + 1) & 0xFF),
}


@needs_all
@pytest.mark.parametrize("name", sorted(CASES))
def test_runs_like_python(name, tmp_path):
    func, args, model = CASES[name]
    out = build_and_run(tmp_path, program(func, args))
    assert out["end"]["reason"] == "exit", out["end"]
    assert out["exit_code"] & MASK == model(*args) & MASK


@needs_all
def test_hello_world_prints_through_the_console_port(tmp_path):
    src = (HERE / "codegen/hello.ll").read_text()
    out = build_and_run(tmp_path, src)
    assert bytes.fromhex(out["console"]["hex"]) == b"Hello, world\n"
    assert out["end"]["reason"] == "exit" and out["exit_code"] == 0


@pytest.mark.skipif(LLC is None, reason="llc is not built")
def test_function_size_cap_is_an_error_not_a_miscompile(tmp_path):
    body = "\n".join(f"  %v{i} = mul i32 %v{i - 1}, %x" for i in range(1, 12000))
    (tmp_path / "big.ll").write_text(f"define i32 @big(i32 %x) nounwind {{\n  %v0 = add i32 %x, 1\n{body}\n  ret i32 %v11999\n}}\n")
    r = subprocess.run([LLC, "-mtriple=aeon-unknown-elf", f"-aeon-board={BOARD}", "big.ll", "-o", "/dev/null"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1 and "bytes, above the" in r.stderr, r.stderr[-400:]
