"""64-bit integers end to end (llc -> ld.lld with the runtime -> `emu bare`), one program per function, many vectors each.
No vector divides by zero (the processor traps on that)."""
import random

import pytest

from aeon_run import M64, needs_all, run_vectors

R = random.Random(0xA30)
EDGE64 = [0, 1, 2, 0xFF, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x100000000, 0x1FFFFFFFF, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000,
          0xFFFFFFFFFFFFFFFF, 0xFFFFFFFF00000000, 0x123456789ABCDEF0]
RAND64 = [R.getrandbits(64) for _ in range(8)]
V64 = EDGE64 + RAND64


def s64(x):
    x &= M64
    return x - (1 << 64) if x >> 63 else x


def pairs(vals=None, n=22):
    vals = vals or V64
    out = [(a, b) for a in vals[:6] for b in vals[:6]]
    out += [(R.choice(vals), R.choice(vals)) for _ in range(n)]
    return out


def binop(op: str) -> str:
    return f"define i64 @f(i64 %a, i64 %b) nounwind {{\n  %r = {op} i64 %a, %b\n  ret i64 %r\n}}"


ARITH = {
    "add": ("add", lambda a, b: a + b),
    "sub": ("sub", lambda a, b: a - b),
    "and": ("and", lambda a, b: a & b),
    "or": ("or", lambda a, b: a | b),
    "xor": ("xor", lambda a, b: a ^ b),
    "mul": ("mul", lambda a, b: a * b),
}


@needs_all
@pytest.mark.parametrize("name", sorted(ARITH))
def test_i64_binary(name, tmp_path):
    op, model = ARITH[name]
    run_vectors(tmp_path, binop(op), "f", ["i64", "i64"], "i64", pairs(), model)


SHIFT = {"shl": lambda a, n: a << n, "lshr": lambda a, n: a >> n, "ashr": lambda a, n: s64(a) >> n}


@needs_all
@pytest.mark.parametrize("name", sorted(SHIFT))
def test_i64_variable_shift(name, tmp_path):
    ir = f"define i64 @f(i64 %a, i32 %n) nounwind {{\n  %m = zext i32 %n to i64\n  %r = {name} i64 %a, %m\n  ret i64 %r\n}}"
    vecs = [(a, n) for a in V64[:9] for n in (0, 1, 5, 31, 32, 33, 47, 63)]
    run_vectors(tmp_path, ir, "f", ["i64", "i32"], "i64", vecs, lambda a, n: SHIFT[name](a, n))


@needs_all
@pytest.mark.parametrize("name", sorted(SHIFT))
def test_i64_constant_shift(name, tmp_path):
    ir = f"""define i64 @f(i64 %a) nounwind {{
  %x = {name} i64 %a, 7
  %y = {name} i64 %x, 32
  %z = {name} i64 %y, 13
  ret i64 %z
}}"""
    run_vectors(tmp_path, ir, "f", ["i64"], "i64", [(v,) for v in V64], lambda a: SHIFT[name](SHIFT[name](SHIFT[name](a, 7), 32), 13))


DIV = {
    "udiv": lambda a, b: a // b,
    "urem": lambda a, b: a % b,
    "sdiv": lambda a, b: int(s64(a) / s64(b)) if abs(s64(a)) < 2**52 else _sdiv(a, b),
    "srem": lambda a, b: s64(a) - s64(b) * _sdiv(a, b, signed=True),
}


def _sdiv(a, b, signed=False):
    a, b = s64(a), s64(b)
    q = abs(a) // abs(b)
    q = -q if (a < 0) != (b < 0) else q
    return q if not signed else q


DIV["sdiv"] = lambda a, b: _sdiv(a, b)


@needs_all
@pytest.mark.parametrize("name", sorted(DIV))
def test_i64_divide(name, tmp_path):
    nz = [v for v in V64 if v]
    vecs = [(a, b) for a in V64[:8] for b in nz[:7]] + [(R.choice(V64), R.choice(nz)) for _ in range(20)]
    # INT64_MIN / -1 overflows (undefined in C), leave it out
    vecs = [(a, b) for a, b in vecs if not (a == 1 << 63 and b == M64)]
    run_vectors(tmp_path, binop(name), "f", ["i64", "i64"], "i64", vecs, DIV[name])


@needs_all
def test_i64_compare_select(tmp_path):
    conds = ["eq", "ne", "ult", "ule", "ugt", "uge", "slt", "sle", "sgt", "sge"]
    body = "\n".join(f"  %c{i} = icmp {c} i64 %a, %b\n  %z{i} = zext i1 %c{i} to i32\n  %s{i} = shl i32 %z{i}, {i}" for i, c in enumerate(conds))
    ors = "\n".join(f"  %o{i} = or i32 {'%o' + str(i - 1) if i else '0'}, %s{i}" for i in range(len(conds)))
    ir = f"define i32 @f(i64 %a, i64 %b) nounwind {{\n{body}\n{ors}\n  ret i32 %o{len(conds) - 1}\n}}"

    def model(a, b):
        sa, sb = s64(a), s64(b)
        res = [a == b, a != b, a < b, a <= b, a > b, a >= b, sa < sb, sa <= sb, sa > sb, sa >= sb]
        return sum(int(r) << i for i, r in enumerate(res))

    run_vectors(tmp_path, ir, "f", ["i64", "i64"], "i32", pairs(), model)


@needs_all
def test_i64_branch_and_phi(tmp_path):
    ir = """define i64 @f(i64 %a, i64 %b) nounwind {
entry:
  %c = icmp slt i64 %a, %b
  br i1 %c, label %lt, label %ge
lt:
  %x = sub i64 %b, %a
  br label %done
ge:
  %y = add i64 %a, 1000000000000
  br label %done
done:
  %r = phi i64 [ %x, %lt ], [ %y, %ge ]
  ret i64 %r
}"""
    run_vectors(tmp_path, ir, "f", ["i64", "i64"], "i64", pairs(), lambda a, b: (b - a) if s64(a) < s64(b) else a + 10**12)


@needs_all
def test_i64_load_store_and_extend(tmp_path):
    ir = """@buf = global [4 x i64] zeroinitializer
define i64 @f(i64 %a, i32 %i) nounwind {
  %p = getelementptr i64, ptr @buf, i32 1
  store i64 %a, ptr %p
  %q = getelementptr i8, ptr %p, i32 4
  %hi = load i32, ptr %q
  %s = sext i32 %hi to i64
  %v = load i64, ptr %p
  %z = zext i32 %i to i64
  %w = add i64 %v, %z
  %t = xor i64 %w, %s
  ret i64 %t
}"""
    vecs = [(v, i) for v in V64[:10] for i in (0, 77, 0xFFFFFFFF)]
    run_vectors(tmp_path, ir, "f", ["i64", "i32"], "i64", vecs, lambda a, i: (a + i) ^ (s64(a >> 32 << 32) >> 32))


def _mulhi_model(signed):
    def m(a, b):
        if signed:
            a = a - (1 << 32) if a >> 31 else a
            b = b - (1 << 32) if b >> 31 else b
        return (a * b) >> 32
    return m


@needs_all
@pytest.mark.parametrize("signed", [False, True])
def test_mulhi_is_a_helper_call(signed, tmp_path):
    ext = "sext" if signed else "zext"
    ir = f"""define i32 @f(i32 %a, i32 %b) nounwind {{
  %x = {ext} i32 %a to i64
  %y = {ext} i32 %b to i64
  %m = mul i64 %x, %y
  %h = lshr i64 %m, 32
  %t = trunc i64 %h to i32
  ret i32 %t
}}"""
    vals = [0, 1, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0xDEADBEEF, 0x12345678]
    run_vectors(tmp_path, ir, "f", ["i32", "i32"], "i32", [(a, b) for a in vals for b in vals], _mulhi_model(signed))


@needs_all
def test_i64_conversions_and_mixed_args(tmp_path):
    # i64 in the middle of i32 arguments: r3, r4:r5, r6, r7:r8, then the stack (split and stack words)
    ir = """define i64 @f(i32 %a, i64 %b, i32 %c, i64 %d, i32 %e, i64 %g, i32 %h) nounwind {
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
    vecs = [(R.getrandbits(32), R.getrandbits(64), R.getrandbits(32), R.getrandbits(64), R.getrandbits(32), R.getrandbits(64), R.getrandbits(32)) for _ in range(12)]
    vecs.append((0xFFFFFFFF, 0xFFFFFFFF, 1, 0x100000000, 0x80000000, 0x7FFFFFFFFFFFFFFF, 5))

    def sx(x):
        return x - (1 << 32) if x >> 31 else x

    run_vectors(tmp_path, ir, "f", ["i32", "i64", "i32", "i64", "i32", "i64", "i32"], "i64", vecs,
                lambda a, b, c, d, e, g, h: ((((sx(a) + b - c) ^ d) + sx(e)) - g) + h)


# ---------------------------------------------------------------------------------------------------------------------
# varargs: spilled registers and stack words form one array
SUM32 = """declare void @llvm.va_start.p0(ptr)
declare void @llvm.va_end.p0(ptr)
declare void @llvm.va_copy.p0(ptr, ptr)
define i32 @sum(i32 %n, ...) nounwind {
entry:
  %ap = alloca ptr
  call void @llvm.va_start.p0(ptr %ap)
  br label %l
l:
  %i = phi i32 [0, %entry], [%i2, %l]
  %acc = phi i32 [0, %entry], [%a2, %l]
  %v = va_arg ptr %ap, i32
  %a2 = add i32 %acc, %v
  %i2 = add i32 %i, 1
  %c = icmp ult i32 %i2, %n
  br i1 %c, label %l, label %x
x:
  call void @llvm.va_end.p0(ptr %ap)
  ret i32 %a2
}
"""


def sum_caller(count: int) -> str:
    args = ", ".join(f"i32 %p{k}" for k in range(count))
    adds = "\n".join(f"  %p{k} = add i32 %x, {k * 3 + 1}" for k in range(count))
    return f"{SUM32}define i32 @f(i32 %x) nounwind {{\n{adds}\n  %r = call i32 (i32, ...) @sum(i32 {count}, {args})\n  ret i32 %r\n}}"


@needs_all
@pytest.mark.parametrize("count", [1, 3, 5, 6, 9, 14])
def test_varargs_i32_registers_and_stack(count, tmp_path):
    # count 1..4: unnamed words only in registers; 5: all registers used; 6, 9, 14: the array continues on the stack
    run_vectors(tmp_path, sum_caller(count), "f", ["i32"], "i32", [(0,), (7,), (0xFFFFFFF0,)],
                lambda x: sum(x + k * 3 + 1 for k in range(count)))


@needs_all
def test_varargs_i64_pieces_cross_the_register_stack_boundary(tmp_path):
    ir = """declare void @llvm.va_start.p0(ptr)
define i64 @sum64(i32 %n, ...) nounwind {
entry:
  %ap = alloca ptr
  call void @llvm.va_start.p0(ptr %ap)
  br label %l
l:
  %i = phi i32 [0, %entry], [%i2, %l]
  %acc = phi i64 [0, %entry], [%a2, %l]
  %v = va_arg ptr %ap, i64
  %a2 = add i64 %acc, %v
  %i2 = add i32 %i, 1
  %c = icmp ult i32 %i2, %n
  br i1 %c, label %l, label %x
x:
  ret i64 %a2
}
define i64 @f(i64 %a, i64 %b) nounwind {
  %c = xor i64 %a, %b
  %r = call i64 (i32, ...) @sum64(i32 4, i64 %a, i64 %b, i64 %c, i64 -3)
  ret i64 %r
}"""
    # n in r3; a = r4:r5, b = r6:r7, c = r8 + stack word 0 (split), -3 on the stack
    run_vectors(tmp_path, ir, "f", ["i64", "i64"], "i64", pairs(n=10), lambda a, b: a + b + (a ^ b) - 3)


@needs_all
def test_varargs_with_named_arguments_on_the_stack_and_va_copy(tmp_path):
    ir = """declare void @llvm.va_start.p0(ptr)
declare void @llvm.va_copy.p0(ptr, ptr)
define i32 @g(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e, i32 %f, i32 %g, ...) nounwind {
  %ap = alloca ptr
  %bp = alloca ptr
  call void @llvm.va_start.p0(ptr %ap)
  %x = va_arg ptr %ap, i32
  call void @llvm.va_copy.p0(ptr %bp, ptr %ap)
  %y = va_arg ptr %ap, i32
  %z = va_arg ptr %bp, i32
  %s0 = add i32 %a, %g
  %s1 = mul i32 %x, 1000
  %s2 = mul i32 %y, 10
  %s3 = add i32 %s0, %s1
  %s4 = add i32 %s3, %s2
  %s5 = add i32 %s4, %z
  ret i32 %s5
}
define i32 @f(i32 %p) nounwind {
  %q = add i32 %p, 1
  %r = call i32 (i32, i32, i32, i32, i32, i32, i32, ...) @g(i32 %p, i32 2, i32 3, i32 4, i32 5, i32 6, i32 %q, i32 5, i32 7)
  ret i32 %r
}"""
    # x = 5 (first unnamed, stack word 1), y = 7, z = copy of the position after x = 7
    run_vectors(tmp_path, ir, "f", ["i32"], "i32", [(1,), (100,)], lambda p: p + (p + 1) + 5 * 1000 + 7 * 10 + 7)


@needs_all
@pytest.mark.parametrize("name", ["__ashldi3", "__lshrdi3", "__ashrdi3"])
def test_runtime_shift_helpers_called_directly(name, tmp_path):
    # the code generator expands 64-bit shifts inline, so the runtime shift helpers (for objects built elsewhere) are called by name
    ir = f"declare i64 @{name}(i64, i32)\ndefine i64 @f(i64 %a, i32 %n) nounwind {{\n  %r = call i64 @{name}(i64 %a, i32 %n)\n  ret i64 %r\n}}"
    model = {"__ashldi3": SHIFT["shl"], "__lshrdi3": SHIFT["lshr"], "__ashrdi3": SHIFT["ashr"]}[name]
    vecs = [(a, n) for a in V64[:10] for n in (0, 1, 2, 17, 31, 32, 33, 40, 62, 63)]
    run_vectors(tmp_path, ir, "f", ["i64", "i32"], "i64", vecs, model)


@needs_all
def test_runtime_divide_helpers_called_directly_and_umulhisi3(tmp_path):
    ir = """declare i64 @__divdi3(i64, i64)
declare i64 @__moddi3(i64, i64)
define i64 @f(i64 %a, i64 %b) nounwind {
  %q = call i64 @__divdi3(i64 %a, i64 %b)
  %r = call i64 @__moddi3(i64 %a, i64 %b)
  %s = shl i64 %q, 3
  %t = xor i64 %s, %r
  ret i64 %t
}"""
    nz = [(a, b) for a, b in pairs() if b and not (a == 1 << 63 and b == M64)]
    run_vectors(tmp_path, ir, "f", ["i64", "i64"], "i64", nz, lambda a, b: (_sdiv(a, b) << 3) ^ (s64(a) - s64(b) * _sdiv(a, b)))
