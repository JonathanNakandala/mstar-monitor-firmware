"""How clang passes values: narrow integers are extended by the caller, float is one word, double and long long are two, structs of 1 to 8
bytes travel in one or two words, larger ones through a pointer to a copy the caller made, and empty ones not at all. First read from
the LLVM IR, then checked by running a program in `emu bare`.
"""
import re
import struct
import subprocess
import tempfile
from pathlib import Path


from clang_run import BASE, CLANG, ir, needs_clang
import aeon_run as ar

pytestmark = needs_clang
DEF = "typedef struct { int a, b; } S8; typedef struct { char a, b, c; } S3; typedef struct { int a[5]; } B; typedef struct { short a; char b; } S4;\n" \
      "typedef struct { char a; short b; char c; int d; } S12; typedef struct { } E;\n"


def sig(src: str, name: str) -> str:
    m = re.search(r"^define [^\n]*@" + name + r"\([^\n]*", ir(DEF + src), re.M)
    assert m, name
    return m.group(0)


def test_scalars_and_words():
    s = sig("long long f(int x, long long y, unsigned char c, short s){ return x + y + c + s; }", "f")
    assert "i64 @f(i32 noundef %x, i64 noundef %y, i8 noundef zeroext %c, i16 noundef signext %s)" in s
    s = sig("double g(float a, double b){ return a + b; }", "g")
    assert "double @g(float noundef %a, double noundef %b)" in s


def test_narrow_results_are_extended_by_the_callee():
    assert "signext i8 @a(" in sig("signed char a(int x){ return x; }", "a")
    assert "zeroext i16 @b(" in sig("unsigned short b(int x){ return x; }", "b")


def test_small_aggregates_are_words_in_memory_order():
    assert "i32 %s.coerce" in sig("int f(S3 s, int k){ return s.a + s.c + k; }", "f")        # 3 bytes: one word
    assert "i32 %s.coerce" in sig("int f(S4 s){ return s.a + s.b; }", "f")                    # 4 bytes
    assert "i32 %s.coerce0, i32 %s.coerce1" in sig("int f(S8 s){ return s.a + s.b; }", "f")   # 8 bytes: two words


def test_large_aggregates_are_a_pointer_to_a_copy_never_byval():
    s = sig("int f(B b, int k){ b.a[0] = 1; return b.a[4] + k; }", "f")
    assert re.search(r"\(ptr [^%]*%b, i32 noundef %k\)", s) and "byval(" not in s
    s = sig("int g(S12 s, int k){ return s.d + k; }", "g")
    assert "byval(" not in s and re.search(r"\(ptr [^%]*%s, i32", s)  # 12 bytes: through memory
    assert "byval(" not in ir(DEF + "int h(B *p){ extern int f(B, int); return f(*p, 1); }")


def test_aggregate_results():
    assert "{ i32, i32 } @f(" in sig("S8 f(int x){ S8 r = {x, x}; return r; }", "f")
    assert "i32 @g(" in sig("S3 g(int x){ S3 r = {1, 2, 3}; return r; }", "g")
    s = sig("B h(int x){ B r = {{x}}; return r; }", "h")
    assert "void @h(ptr" in s and "sret(%struct.B)" in s


def test_empty_aggregates_are_dropped_and_variadics_keep_the_prototype():
    s = sig("int f(E e, int x){ return x; }", "f")
    assert re.search(r"@f\(i32 noundef (returned )?%x\)", s)
    s = sig("int v(int n, ...){ return n; }", "v")
    assert re.search(r"\(i32 noundef (returned )?%n, \.\.\.\)", s)


def test_va_arg_walks_four_byte_slots():
    text = ir(DEF + "#include <stdarg.h>\nlong long q(int n, ...){ va_list ap; va_start(ap, n); long long r = va_arg(ap, long long); S8 s = va_arg(ap, S8); B b = va_arg(ap, B); va_end(ap); return r + s.a + b.a[0]; }")
    assert "getelementptr inbounds nuw i8, ptr" in text
    # slots: the long long takes 8 (offset 0 to 8), the S8 two words (8 to 16), the big struct a pointer slot (16 to 20)
    assert [int(x) for x in re.findall(r"getelementptr inbounds nuw i8, ptr %argp\.cur, i32 (\d+)", text)] == [8, 16, 20]
    assert "llvm.va_start" in text and re.search(r"load i64, ptr %argp\.cur, align 4", text)  # the 64-bit load is only word aligned


PROG = r"""
#include <stdarg.h>
typedef struct { int a, b; } S8; typedef struct { char a, b, c; } S3; typedef struct { int a[5]; } B; typedef struct { short a; char b; } S4;
#define NI __attribute__((noinline))
#define CON (*(volatile unsigned char *)0xA0FF0000u)
#define EXIT (*(volatile unsigned *)0xA0FF0004u)
static void out32(unsigned v) { for (int i = 0; i < 4; i++) CON = (unsigned char)(v >> (8 * i)); }
NI long long f_mix(int x, long long y, int z) { return y * 3 + x - z; }
NI int f_s8(S8 s, int k) { return s.a * 10 + s.b + k; }
NI int f_s3(S3 s, int k) { return s.a + s.b * 2 + s.c * 3 + k; }
NI int f_s4(S4 s, int k) { return s.a * 100 + s.b + k; }
NI int f_big(B b, int k) { b.a[0] = 99; return b.a[0] + b.a[4] + k; }
NI B r_big(int x) { B r; for (int i = 0; i < 5; i++) r.a[i] = x + i; return r; }
NI S8 r_s8(int x) { S8 r = { x, x * 2 }; return r; }
NI S3 r_s3(int x) { S3 r = { (char)x, (char)(x + 1), (char)(x + 2) }; return r; }
NI double f_dbl(double a, float b, int c) { return a * 2.0 + b + c; }
NI signed char f_sc(signed char c, unsigned char u) { return (signed char)(c + u); }
NI int f_va(int n, ...) {
  va_list ap; va_start(ap, n); int s = 0;
  while (n--) s += va_arg(ap, int);
  long long q = va_arg(ap, long long); double d = va_arg(ap, double); S8 t = va_arg(ap, S8); B b = va_arg(ap, B);
  va_end(ap);
  return s + (int)(q >> 32) * 1000 + (int)(d * 10) + t.a * 100 + t.b + b.a[4];
}
void _start(void) {
  long long m = f_mix(7, (1LL << 33) + 5, 2); out32((unsigned)m); out32((unsigned)(m >> 32));
  S8 s8 = { 3, 4 }; out32(f_s8(s8, 5));
  S3 s3 = { 1, 2, 3 }; out32(f_s3(s3, 4));
  S4 s4 = { 5, 6 }; out32(f_s4(s4, 7));
  B b = { { 1, 2, 3, 4, 5 } }; out32(f_big(b, 1)); out32(b.a[0]);
  B rb = r_big(10); out32(rb.a[0] + rb.a[1] + rb.a[2] + rb.a[3] + rb.a[4]);
  S8 r8 = r_s8(21); out32(r8.a); out32(r8.b);
  S3 r3 = r_s3(40); out32(r3.a + r3.b * 100 + r3.c * 10000);
  out32((unsigned)(int)(f_dbl(2.5, 0.25f, 3) * 100));
  out32((unsigned)(int)f_sc(-100, 250));
  S8 vs = { 3, 4 }; B vb = { { 1, 2, 3, 4, 5 } };
  out32(f_va(2, 10, 20, 5000000000LL, 1.5, vs, vb));
  EXIT = 0;
  for (;;) ;
}
"""
EXPECT = [(((1 << 33) + 5) * 3 + 7 - 2) & 0xFFFFFFFF, ((((1 << 33) + 5) * 3 + 7 - 2) >> 32) & 0xFFFFFFFF, 39, 18, 506 + 7 - 1 + 1, 105, 1, 60, 21, 42,
          40 + 41 * 100 + 42 * 10000, 825, (-100 + 250 + 128) % 256 - 128 & 0xFFFFFFFF, 30 + 1000 + 15 + 304 + 5]
EXPECT[4] = 5 * 100 + 6 + 7


@ar.needs_all
def test_end_to_end_abi_through_clang_lld_and_emu():
    with tempfile.TemporaryDirectory(prefix="clang1_e2e_") as t:
        tmp = Path(t)
        (tmp / "p.c").write_text(PROG)
        r = subprocess.run([str(CLANG), *BASE, "-O1", "-c", str(tmp / "p.c"), "-o", str(tmp / "p.o")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        out = ar.link_run(tmp, [tmp / "p.o", ar.runtime_obj()])
    assert out["end"]["reason"] == "exit", out["end"]
    got = struct.unpack(f"<{len(EXPECT)}I", bytes.fromhex(out["console"]["hex"]))
    assert list(got) == EXPECT
