"""Small programs that once broke the compiler, each compiled and run in `emu bare`: copies and fills of more than a few bytes, a loop with
two ways out, 64-bit values on the stack, the layout of structs with 64-bit members, and functions that return a large struct.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

import clang_run as L

pytestmark = pytest.mark.skipif(not L.available, reason="the target-aware clang, llc, lld or emu bare is absent")
ar = L.ar
REPRO = Path(__file__).resolve().parent / "repro"
SPS = (0x800000, 0x7FFFFC, 0x7FFFF8, 0x7FFFFC - 8)  # r1 = 0 mod 8 and 4 mod 8, twice


def build(src: Path, out: Path, level: str, extra: list[str] | None = None) -> Path:
    r = L.cc(src, out, level, extra)
    assert r.returncode == 0, (src.name, level, L.reason(r.stderr))
    return out


def run_vec(tmp: Path, objs: list[Path], entry: str, argtys: list[str], vectors: list[tuple], sp: int, preload: dict | None = None) -> list[dict]:
    elf = ar.link_elf(tmp, [*objs, ar.runtime_obj()], entry=entry)
    (tmp / "v.json").write_text(json.dumps(ar.vector_doc(argtys, vectors, preload)))
    out = subprocess.run([str(ar.EMU), "bare", str(elf), "--vectors", str(tmp / "v.json"), "--sp", hex(sp)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-300:]
    return json.loads(out.stdout)["vectors"]


# ---- 64-bit values on the stack ----

@pytest.mark.parametrize("level", ["O0", "O1", "Os", "O2"])
def test_b3_u64_local_is_right_at_every_stack_parity(level, tmp_path):
    obj = build(REPRO / "b3_u64_local.c", tmp_path / "b3.o", level)
    vals = [(0x1122334455667788,), (0xFFFFFFFF00000001,), (0x8000000000000000,), (0x00000000DEADBEEF,)]
    for sp in SPS:
        got = run_vec(tmp_path, [obj], "f", ["i64"], vals, sp)
        for v, g in zip(vals, got):
            assert (g["r4"] << 32 | g["r3"]) == v[0], (level, hex(sp), hex(v[0]), g)


def test_b3_no_stack_address_is_formed_with_or(tmp_path):
    """The cause of the defect was `ori` on a frame address (`r1 | 4`): no frame address may be built with an or at any level."""
    for level in ("O0", "O1", "Os", "O2"):
        r = subprocess.run([str(L.CLANG), *L.BASE, f"-{level}", "-S", "-o", "-", str(REPRO / "b3_u64_local.c")], capture_output=True, text=True)
        assert r.returncode == 0
        assert not re.search(r"\bori\b", r.stdout), level


def test_b3_alloca_alignment_is_capped_at_the_abi_stack_alignment(tmp_path):
    ir = tmp_path / "a.ll"
    ir.write_text('define i64 @f(i64 %a) {\n  %t = alloca i64, align 8\n  store volatile i64 %a, ptr %t, align 8\n  %v = load volatile i64, ptr %t, align 8\n  ret i64 %v\n}\n')
    r = subprocess.run([str(ar.LLC), "-mtriple=aeon-unknown-elf", f"-aeon-board={L.BOARD}", "-O1", str(ir), "-o", "-"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-300:]
    assert "ori" not in r.stdout


def test_b3_the_stack_is_4_aligned_and_frames_are_not_rounded(tmp_path):
    """The ABI keeps r1 4-aligned, so 64-bit locals are placed on 4. A frame of an odd number of words shows it."""
    r = subprocess.run([str(L.CLANG), *L.BASE, "-O1", "-S", "-o", "-", "-x", "c", "-"], input=
                       "typedef unsigned long long u64; extern void g(volatile u64 *, int);\n"
                       "u64 f(u64 a, int x) { volatile u64 t = a; volatile int k[2]; k[0] = x; k[1] = x; g(&t, x); return t + k[0]; }\n",
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-300:]
    m = re.search(r"addi\s+r1,r1,-0x([0-9a-f]+)", r.stdout)
    assert m and int(m.group(1), 16) % 8 == 4, m and m.group(0)


# ---- long copies and fills ----

@pytest.mark.parametrize("level", ["O0", "O1", "Os", "O2"])
def test_b1_long_copies_and_fills_are_calls_and_run(level, tmp_path):
    src = tmp_path / "t.c"
    src.write_text('''
typedef unsigned char u8;
void copy12(char *d, const char *s) { __builtin_memcpy(d, s, 12); }
void copy40(int *d, const int *s) { __builtin_memcpy(d, s, 40); }
void fill9(char *d) { __builtin_memset(d, 0, 9); }
void fill20(char *d, int v) { __builtin_memset(d, v, 20); }
void move16(char *d, const char *s) { __builtin_memmove(d, s, 16); }
typedef struct { u8 b[37]; } Odd;
Odd mk(Odd o) { o.b[3] ^= 1; return o; }
unsigned go(void) {
  char a[64], b[64]; int w[10], x[10]; unsigned i, h = 0;
  for (i = 0; i < 64; i++) { a[i] = (char)(i * 7 + 1); b[i] = 0; }
  copy12(b + 1, a + 2); for (i = 0; i < 64; i++) h = h * 31 + (u8)b[i];
  for (i = 0; i < 10; i++) w[i] = (int)(i * 1000003u);
  copy40(x, w); for (i = 0; i < 10; i++) h = h * 31 + (unsigned)x[i];
  fill9(b + 3); fill20(b + 30, 0x5A); for (i = 0; i < 64; i++) h = h * 31 + (u8)b[i];
  move16(a + 3, a); move16(a, a + 5); for (i = 0; i < 64; i++) h = h * 31 + (u8)a[i];
  { Odd o, p; for (i = 0; i < 37; i++) o.b[i] = (u8)(i + 9); p = mk(o); for (i = 0; i < 37; i++) h = h * 31 + p.b[i] + 3 * o.b[i]; }
  return h;
}
''')
    obj = build(src, tmp_path / "t.o", level, ["-w"])
    libs = L.libc_objs(tmp_path)
    assert libs
    got = []
    for sp in SPS:
        v = run_vec(tmp_path, [obj, *libs], "go", [], [()], sp)
        got.append(v[0]["r3"])
    assert len(set(got)) == 1, got
    # the same function on the host gives the expected value
    host = tmp_path / "host.c"
    host.write_text(src.read_text().replace("unsigned go(void)", "unsigned go(void)") + "\n#include <stdio.h>\nint main(void){ printf(\"%u\\n\", go()); return 0; }\n")
    subprocess.run(["clang", "-w", "-O1", str(host), "-o", str(tmp_path / "host")], check=True)
    want = int(subprocess.run([str(tmp_path / "host")], capture_output=True, text=True, check=True).stdout)
    assert got[0] == want, (hex(got[0]), hex(want))


def test_b1_a_long_copy_is_a_call_to_memcpy_and_a_fill_to_memset(tmp_path):
    for src, sym in (("b1_memcpy12.c", "memcpy"), ("b1_memset9.c", "memset")):
        r = subprocess.run([str(L.CLANG), *L.BASE, "-O1", "-S", "-o", "-", str(REPRO / src)], capture_output=True, text=True)
        assert r.returncode == 0 and re.search(rf"jal\s+{sym}\b", r.stdout), (src, r.stderr[-200:])


def test_b1_short_copies_stay_inline(tmp_path):
    src = tmp_path / "s.c"
    src.write_text("void c8(char *d, const char *s) { __builtin_memcpy(d, s, 8); }\nvoid c32(int *d, const int *s) { __builtin_memcpy(d, s, 32); }\n")
    r = subprocess.run([str(L.CLANG), *L.BASE, "-O1", "-S", "-o", "-", str(src)], capture_output=True, text=True)
    assert r.returncode == 0 and "jal" not in r.stdout


# ---- a loop with two ways out ----

@pytest.mark.parametrize("level", ["O0", "O1", "Os", "O2"])
def test_b2_loop_with_two_returns_compiles_and_is_right(level, tmp_path):
    obj = build(REPRO / "b2_two_returns.c", tmp_path / "b2.o", level)
    vals = [(n,) for n in (0, 1, 2, 3, 10, 11, 100, 101, 1000)]
    for sp in SPS[:2]:
        got = run_vec(tmp_path, [obj], "f", ["i32"], vals, sp)
        for (n,), g in zip(vals, got):
            assert g["r3"] == (1 if n % 2 == 0 else 0), (level, n, g)


def test_b2_an_empty_entry_block_does_not_trip_the_frame_code(tmp_path):
    ir = tmp_path / "e.ll"
    ir.write_text("define i32 @f(i32 %n) {\nentry:\n  br label %l\nl:\n  %i = phi i32 [ %n, %entry ], [ %j, %c ]\n  switch i32 %i, label %c [ i32 0, label %r0 i32 1, label %r1 ]\n"
                  "c:\n  %j = add i32 %i, -2\n  br label %l\nr0:\n  ret i32 1\nr1:\n  ret i32 0\n}\n")
    for opt in ("-O0", "-O1", "-O2"):
        r = subprocess.run([str(ar.LLC), "-mtriple=aeon-unknown-elf", f"-aeon-board={L.BOARD}", opt, str(ir), "-o", "-"], capture_output=True, text=True)
        assert r.returncode == 0, (opt, r.stderr[-300:])


# ---- struct layout ----

def test_b4_layout_equals_that_of_the_original_compiler(tmp_path):
    r = subprocess.run([str(L.CLANG), *L.BASE, "-O1", "-S", "-o", "-", str(REPRO / "b4_layout.c")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    words = [int(x) for x in re.findall(r"^\s*\.long\s+(\d+)", r.stdout.split("layout:", 1)[1], re.M)[:5]]
    assert words == [24, 8, 8, 16, 8]


def test_b4_data_layout_and_global_alignment_agree(tmp_path):
    r = subprocess.run([str(L.CLANG), *L.BASE, "-O1", "-S", "-emit-llvm", "-o", "-", "-x", "c", "-"], input=
                       "struct S { char a; long long b; char c; } s; double d; long long q;\n", capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "i64:64-f64:64" in r.stdout
    assert re.search(r"@s = .*align 8", r.stdout) and re.search(r"@d = .*align 8", r.stdout) and re.search(r"@q = .*align 8", r.stdout)


def test_b4_struct_with_64_bit_member_passed_and_returned(tmp_path):
    """A pointer to a struct whose 64-bit member is at offset 8, handed over with r1 = 4 mod 8 in the caller: callee and caller must agree on offsets."""
    src = tmp_path / "s.c"
    src.write_text('''typedef unsigned long long u64;
typedef struct { unsigned char t; u64 v; unsigned char u; } A;
static __attribute__((noinline)) A mk(unsigned s) { A a; a.t = (unsigned char)s; a.v = ((u64)s << 33) | 5u; a.u = (unsigned char)(s + 1); return a; }
static __attribute__((noinline)) u64 use(A a) { return a.v + a.t + a.u; }
static __attribute__((noinline)) u64 viaptr(const A *p) { return p->v ^ p->u; }
u64 f(unsigned s) { A a = mk(s); return use(a) + viaptr(&a) + sizeof(A) + __builtin_offsetof(A, v); }
''')
    obj = build(src, tmp_path / "s.o", "O1")
    host = tmp_path / "h.c"
    host.write_text(src.read_text().replace("sizeof(A) + __builtin_offsetof(A, v)", "24 + 8") + '#include <stdio.h>\nint main(void){ printf("%llu\\n", f(7)); return 0; }\n')
    subprocess.run(["clang", "-w", "-O1", str(host), "-o", str(tmp_path / "h")], check=True)
    want = int(subprocess.run([str(tmp_path / "h")], capture_output=True, text=True, check=True).stdout)
    for sp in SPS:
        g = run_vec(tmp_path, [obj], "f", ["i32"], [(7,)], sp)[0]
        assert (g["r4"] << 32 | g["r3"]) == want, (hex(sp), g)


# ---- returning a large struct ----

SRET_SRC = '''typedef struct { unsigned w[5]; } S5;
static __attribute__((noinline)) void clobber(unsigned *p) { p[0] += 1; }
S5 f(unsigned s, unsigned *scratch) {
  S5 r; unsigned i;
  for (i = 0; i < 5; i++) { r.w[i] = s * (i + 3); clobber(scratch); }
  return r;
}
typedef struct { unsigned a, b, c; } S3;
S3 g(unsigned x) { S3 r; r.a = x; r.b = x * 3; r.c = x + 9; return r; }
'''


@pytest.mark.parametrize("level", ["O0", "O1", "Os", "O2"])
def test_p1_sret_callee_returns_the_hidden_pointer_in_r3(level, tmp_path):
    src = tmp_path / "p1.c"
    src.write_text(SRET_SRC)
    obj = build(src, tmp_path / "p1.o", level)
    buf = ar.BUF_ADDR
    for entry, argtys, vec, size in (("f", ["ptr", "i32", "ptr"], (buf + 64, 5, buf + 200), 20), ("g", ["ptr", "i32"], (buf + 128, 11), 12)):
        got = run_vec(tmp_path, [obj], entry, argtys, [vec], 0x7FFFFC, preload={buf: bytes(512)})
        assert got[0]["r3"] == vec[0], (level, entry, hex(got[0]["r3"]), hex(vec[0]))


def test_p1_the_return_register_copy_is_only_in_functions_with_a_hidden_pointer(tmp_path):
    src = tmp_path / "x.c"
    src.write_text("unsigned h(unsigned x) { return x + 1; }\ntypedef struct { unsigned w[3]; } S;\nS k(unsigned x) { S s = {{x, x, x}}; return s; }\n")
    r = subprocess.run([str(L.CLANG), *L.BASE, "-O1", "-S", "-o", "-", str(src)], capture_output=True, text=True)
    assert r.returncode == 0
    h = r.stdout.split("h:")[1].split(".size")[0]
    assert h.count("\n") < 12 and "jr" in h
