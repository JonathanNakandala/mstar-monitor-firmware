"""Floating point in software, from llc through the linker and the runtime to `emu bare`, compared with numpy. The routines differ from
IEEE 754 on purpose in a few places, to give the results of the firmware's own routines (NaN bits, some conversions of values out of
range, the lowest bit of a large unsigned number): those are listed in compiler/cc/README.md and are not compared here.
"""
import random

import pytest

np = pytest.importorskip("numpy")
from aeon_run import M32, M64, needs_all, run_vectors

R = random.Random(0xC63)
np.seterr(all="ignore")


def f32(b):
    return np.array([b & M32], dtype=np.uint32).view(np.float32)[0]


def b32(x):
    return int(np.array([x], dtype=np.float32).view(np.uint32)[0])


def f64(b):
    return np.array([b & M64], dtype=np.uint64).view(np.float64)[0]


def b64(x):
    return int(np.array([x], dtype=np.float64).view(np.uint64)[0])


def rnd32():
    k = R.randrange(6)
    if k == 0:
        return R.choice([0, 0x80000000, 0x3F800000, 0xBF800000, 0x7F800000, 0xFF800000, 0x7F7FFFFF, 0x00800000, 0x3F000000, 0x40490FDB])
    ex = {1: 127 + R.randrange(-8, 9), 2: R.randrange(1, 255), 3: 127 + R.randrange(-3, 4), 4: 100 + R.randrange(0, 50)}.get(k, 127 + R.randrange(-20, 21))
    return (R.getrandbits(1) << 31) | (ex << 23) | R.getrandbits(23)


def rnd64():
    k = R.randrange(6)
    if k == 0:
        return R.choice([0, 1 << 63, 0x3FF0000000000000, 0xBFF0000000000000, 0x7FF0000000000000, 0xFFF0000000000000, 0x7FEFFFFFFFFFFFFF, 0x0010000000000000, 0x400921FB54442D18])
    ex = {1: 1023 + R.randrange(-8, 9), 2: R.randrange(1, 2047), 3: 1023 + R.randrange(-3, 4), 4: 1000 + R.randrange(0, 50)}.get(k, 1023 + R.randrange(-40, 41))
    return (R.getrandbits(1) << 63) | (ex << 52) | R.getrandbits(52)


def is_nan32(b):
    return (b & 0x7FFFFFFF) > 0x7F800000


def is_nan64(b):
    return (b & 0x7FFFFFFFFFFFFFFF) > 0x7FF0000000000000


def tiny32(b):
    return 0 < (b & 0x7FFFFFFF) < 0x00800000


def tiny64(b):
    return 0 < (b & 0x7FFFFFFFFFFFFFFF) < 0x0010000000000000


def mk32(op):
    return f"define i32 @f(i32 %a, i32 %b) nounwind {{\n  %x = bitcast i32 %a to float\n  %y = bitcast i32 %b to float\n  %r = {op} float %x, %y\n  %z = bitcast float %r to i32\n  ret i32 %z\n}}"


def mk64(op):
    return f"define i64 @f(i64 %a, i64 %b) nounwind {{\n  %x = bitcast i64 %a to double\n  %y = bitcast i64 %b to double\n  %r = {op} double %x, %y\n  %z = bitcast double %r to i64\n  ret i64 %z\n}}"


def check_results(vecs, results, model, isnan, tiny):
    for k, (v, got) in enumerate(zip(vecs, results)):
        want = model(*v)
        if isnan(want):
            assert isnan(got), f"vector {k} {[hex(x) for x in v]}: expected a NaN, got {got:#x}"
        else:
            assert got == want, f"vector {k} {[hex(x) for x in v]}: built {got:#x}, IEEE {want:#x}"


OPS32 = {"fadd": lambda a, b: b32(f32(a) + f32(b)), "fsub": lambda a, b: b32(f32(a) - f32(b)), "fmul": lambda a, b: b32(f32(a) * f32(b)),
         "fdiv": lambda a, b: b32(f32(a) / f32(b))}
OPS64 = {"fadd": lambda a, b: b64(f64(a) + f64(b)), "fsub": lambda a, b: b64(f64(a) - f64(b)), "fmul": lambda a, b: b64(f64(a) * f64(b)),
         "fdiv": lambda a, b: b64(f64(a) / f64(b))}


def vecs(rnd, n, tiny, model):
    out = []
    while len(out) < n:
        a, b = rnd(), rnd()
        if R.random() < 0.3:
            b = a ^ R.choice([1, 2, 0x80000000 if rnd is rnd32 else 1 << 63])
        if tiny(model(a, b)):   # not compared: the firmware's routines treat subnormal results their own way
            continue
        out.append((a, b))
    return out


@needs_all
@pytest.mark.parametrize("op", sorted(OPS32))
def test_f32_arithmetic_is_ieee(op, tmp_path):
    vs = vecs(rnd32, 120, tiny32, OPS32[op])
    from aeon_run import run_vector_batch, link_elf, compile_obj, runtime_obj
    out = run_vector_batch(tmp_path, link_elf(tmp_path, [compile_obj(tmp_path, mk32(op), "p"), runtime_obj()]), ["i32", "i32"], "i32", vs)
    check_results(vs, out, OPS32[op], is_nan32, tiny32)


@needs_all
@pytest.mark.parametrize("op", sorted(OPS64))
def test_f64_arithmetic_is_ieee(op, tmp_path):
    vs = vecs(rnd64, 100, tiny64, OPS64[op])
    from aeon_run import run_vector_batch, link_elf, compile_obj, runtime_obj
    out = run_vector_batch(tmp_path, link_elf(tmp_path, [compile_obj(tmp_path, mk64(op), "p"), runtime_obj()]), ["i64", "i64"], "i64", vs)
    check_results(vs, out, OPS64[op], is_nan64, tiny64)


CMP = ["oeq", "one", "olt", "ole", "ogt", "oge", "ord", "uno", "ueq", "une", "ult", "ule", "ugt", "uge"]


def cmp_model(pred, x, y):
    nan = bool(np.isnan(x) or np.isnan(y))
    o = {"eq": x == y, "ne": x != y, "lt": x < y, "le": x <= y, "gt": x > y, "ge": x >= y}
    if pred == "ord":
        return int(not nan)
    if pred == "uno":
        return int(nan)
    kind, rel = pred[0], pred[1:]
    return int(bool(o[rel]) if not nan else kind == "u")


@needs_all
@pytest.mark.parametrize("pred", CMP)
@pytest.mark.parametrize("width", [32, 64])
def test_float_compare_predicates(pred, width, tmp_path):
    """every predicate, NaN and signed zero included (libgcc convention: a true test must fail on NaN)"""
    ty, ity = ("float", "i32") if width == 32 else ("double", "i64")
    ir = (f"define i32 @f({ity} %a, {ity} %b) nounwind {{\n  %x = bitcast {ity} %a to {ty}\n  %y = bitcast {ity} %b to {ty}\n"
          f"  %c = fcmp {pred} {ty} %x, %y\n  %r = zext i1 %c to i32\n  ret i32 %r\n}}")
    if width == 32:
        edge = [0, 0x80000000, 0x3F800000, 0xBF800000, 0x7F800000, 0xFF800000, 0x7FC00000, 0x7F800001, 0x00000001, 0x80000001]
        rnd, f = rnd32, f32
    else:
        edge = [0, 1 << 63, 0x3FF0000000000000, 0xBFF0000000000000, 0x7FF0000000000000, 0xFFF0000000000000, 0x7FF8000000000000, 0x7FF0000000000001, 1, (1 << 63) | 1]
        rnd, f = rnd64, f64
    vs = [(a, b) for a in edge for b in edge] + [(rnd(), rnd()) for _ in range(40)]
    run_vectors(tmp_path, ir, "f", [ity, ity], "i32", vs, lambda a, b: cmp_model(pred, f(a), f(b)))


@needs_all
def test_int_float_conversions(tmp_path):
    ints = [0, 1, -1, 2, 0x7FFFFFFF, -0x80000000, 0x1000001, -0x1000001, 12345678, -98765432] + [R.getrandbits(R.choice([8, 24, 31])) * R.choice([1, -1]) for _ in range(30)]
    ir = ("define i32 @f(i32 %a) nounwind {\n  %x = sitofp i32 %a to float\n  %y = fptosi float %x to i32\n  %z = bitcast float %x to i32\n  %w = add i32 %y, %z\n  ret i32 %w\n}")
    run_vectors(tmp_path, ir, "f", ["i32"], "i32", [(v & M32,) for v in ints], lambda a: _conv_model(a))


def _conv_model(a):
    s = int(np.array([a & M32], dtype=np.uint32).view(np.int32)[0])
    x = np.float32(s)
    y = int(np.int32(x)) if abs(float(x)) < 2147483648.0 else (0x7FFFFFFF if x > 0 else -0x80000000)
    return (y + b32(x)) & M32


@needs_all
def test_double_conversions_and_extend_trunc(tmp_path):
    ir = ("define i64 @f(i32 %a, i32 %b) nounwind {\n  %x = sitofp i32 %a to double\n  %fb = bitcast i32 %b to float\n  %e = fpext float %fb to double\n"
          "  %s = fadd double %x, %e\n  %t = fptrunc double %s to float\n  %u = fpext float %t to double\n  %r = bitcast double %u to i64\n  ret i64 %r\n}")
    vs = []
    while len(vs) < 60:
        a = R.getrandbits(R.choice([8, 16, 31])) * R.choice([1, -1])
        b = rnd32()
        if is_nan32(b) or tiny32(b):
            continue
        vs.append((a & M32, b))

    def model(a, b):
        s = int(np.array([a], dtype=np.uint32).view(np.int32)[0])
        d = np.float64(s) + np.float64(f32(b))
        return b64(np.float64(np.float32(d)))
    run_vectors(tmp_path, ir, "f", ["i32", "i32"], "i64", vs, model)


@needs_all
def test_float_and_double_arguments_use_the_integer_abi(tmp_path):
    """float one word, double two words low word first, no pair alignment, the tail on the stack: the callee sees the same values"""
    ir = """
define internal double @g(float %a, double %b, float %c, double %d, float %e) noinline nounwind {
  %a1 = fpext float %a to double
  %c1 = fpext float %c to double
  %e1 = fpext float %e to double
  %s1 = fadd double %a1, %b
  %s2 = fadd double %s1, %c1
  %s3 = fsub double %s2, %d
  %s4 = fadd double %s3, %e1
  ret double %s4
}
define i64 @f(i32 %a, i64 %b, i32 %c, i64 %d, i32 %e) nounwind {
  %x = bitcast i32 %a to float
  %y = bitcast i64 %b to double
  %z = bitcast i32 %c to float
  %w = bitcast i64 %d to double
  %v = bitcast i32 %e to float
  %r = call double @g(float %x, double %y, float %z, double %w, float %v)
  %o = bitcast double %r to i64
  ret i64 %o
}"""
    def small32():
        return b32(np.float32(R.uniform(-100, 100)))

    def small64():
        return b64(np.float64(R.uniform(-1000, 1000)))
    vs = [(small32(), small64(), small32(), small64(), small32()) for _ in range(40)]

    def model(a, b, c, d, e):
        s = ((np.float64(f32(a)) + f64(b)) + np.float64(f32(c))) - f64(d)
        return b64(s + np.float64(f32(e)))
    from aeon_run import run_vector_batch, link_elf, compile_obj, runtime_obj
    out = run_vector_batch(tmp_path, link_elf(tmp_path, [compile_obj(tmp_path, ir, "p"), runtime_obj()]), ["i32", "i64", "i32", "i64", "i32"], "i64", vs)
    for v, got in zip(vs, out):
        assert got == model(*v), (v, hex(got))


@needs_all
def test_float_constants_are_integer_immediates_and_neg_abs_are_bit_operations(tmp_path):
    ir = ("define i32 @f(i32 %a) nounwind {\n  %x = bitcast i32 %a to float\n  %n = fneg float %x\n  %p = call float @llvm.fabs.f32(float %n)\n"
          "  %m = fmul float %p, 2.5\n  %z = bitcast float %m to i32\n  ret i32 %z\n}\ndeclare float @llvm.fabs.f32(float)")
    vs = [(b32(np.float32(R.uniform(-50, 50))),) for _ in range(40)]
    run_vectors(tmp_path, ir, "f", ["i32"], "i32", vs, lambda a: b32(np.float32(abs(f32(a))) * np.float32(2.5)))


@needs_all
@pytest.mark.parametrize("kind", ["sitofp_f32", "uitofp_f32", "sitofp_f64", "uitofp_f64"])
def test_64_bit_integer_to_float_is_ieee(kind, tmp_path):
    op, ty = kind.split("_")
    fty = "float" if ty == "f32" else "double"
    ir = (f"define i64 @f(i64 %a) nounwind {{\n  %x = {op} i64 %a to {fty}\n  %y = bitcast {fty} %x to {'i32' if ty == 'f32' else 'i64'}\n"
          f"  %z = {'zext' if ty == 'f32' else 'add'} {'i32 %y to i64' if ty == 'f32' else 'i64 %y, 0'}\n  ret i64 %z\n}}")
    edge = [0, 1, 0xFFFFFFFFFFFFFFFF, 0x8000000000000000, 0x7FFFFFFFFFFFFFFF, 0x20000000000001, 0x1000001, 0x100000000]  # no value just below a float tie: the numpy model would round twice (via double)
    vs = [(v,) for v in edge + [R.getrandbits(R.choice([20, 40, 53, 54, 63, 64])) for _ in range(50)] if not (ty == 'f32' and v >> 54)]

    def model(a):
        v = int(np.array([a], dtype=np.uint64).view(np.int64)[0]) if op == "sitofp" else a
        return b32(np.float32(v)) if ty == "f32" else b64(np.float64(v))
    run_vectors(tmp_path, ir, "f", ["i64"], "i64", vs, model)


@needs_all
@pytest.mark.parametrize("src", ["float", "double"])
@pytest.mark.parametrize("op", ["fptosi", "fptoui"])
def test_float_to_64_bit_integer_in_range(src, op, tmp_path):
    """In-range values only: what happens to the others is our choice, not the standard's."""
    ity = "i32" if src == "float" else "i64"
    ir = (f"define i64 @f({ity} %a) nounwind {{\n  %x = bitcast {ity} %a to {src}\n  %r = {op} {src} %x to i64\n  ret i64 %r\n}}")
    vs = []
    for _ in range(60):
        v = R.uniform(0 if op == "fptoui" else -1, 1) * 2.0 ** R.choice([0, 5, 20, 31, 32, 40, 52, 62])
        vs.append((b32(np.float32(v)) if src == "float" else b64(np.float64(v)),))
    def model(a):
        x = f32(a) if src == "float" else f64(a)
        return int(x) & M64
    run_vectors(tmp_path, ir, "f", [ity], "i64", vs, model)
