"""What the target looks like to a C program: macros, sizes, alignment, struct layout, and what is refused."""

from clang_run import clang, defines, needs_clang

pytestmark = needs_clang


def test_macros_are_ours_and_describe_ilp32_little_endian_soft_float():
    d = defines()
    assert {"__aeon__", "__AEON__", "__AEON_R2__", "__AEON_SOFT_FLOAT__", "__ELF__", "__ILP32__"} <= set(d)
    assert d["__SIZEOF_INT__"] == d["__SIZEOF_LONG__"] == d["__SIZEOF_POINTER__"] == d["__SIZEOF_SIZE_T__"] == "4"
    assert d["__SIZEOF_LONG_LONG__"] == d["__SIZEOF_DOUBLE__"] == d["__SIZEOF_LONG_DOUBLE__"] == "8"
    assert d["__BYTE_ORDER__"] in ("__ORDER_LITTLE_ENDIAN__", d["__ORDER_LITTLE_ENDIAN__"])
    assert "__CHAR_UNSIGNED__" not in d
    assert d["__STDC_HOSTED__"] == "0", "freestanding is the driver default for aeon (no libc)"
    assert not any(k.startswith(("__i386", "__x86", "__arm", "__aarch64", "__mips", "__or1k")) for k in d)
    assert d["__SIZE_TYPE__"] == "unsigned int" and d["__PTRDIFF_TYPE__"] == "int" and d["__INTPTR_TYPE__"] == "int"
    assert d["__INT64_TYPE__"] == "long long int" and d["__INT32_TYPE__"] == "int"
    assert d["__LDBL_MANT_DIG__"] == d["__DBL_MANT_DIG__"] == "53"


LAYOUT = r"""
#include <stddef.h>
_Static_assert(sizeof(char) == 1 && sizeof(short) == 2 && sizeof(int) == 4 && sizeof(long) == 4 && sizeof(long long) == 8, "ints");
_Static_assert(sizeof(void *) == 4 && sizeof(void (*)(void)) == 4 && sizeof(size_t) == 4 && sizeof(ptrdiff_t) == 4, "pointers");
_Static_assert(sizeof(float) == 4 && sizeof(double) == 8 && sizeof(long double) == 8, "floats");
_Static_assert(_Alignof(long long) == 8 && _Alignof(double) == 8 && _Alignof(long double) == 8 && _Alignof(void *) == 4, "align 8 for 64-bit types");
_Static_assert(__alignof__(long long) == 8 && __alignof__(double) == 8, "preferred alignment of a variable");
_Static_assert(_Alignof(max_align_t) == 8 && __BIGGEST_ALIGNMENT__ == 8, "suitable alignment");
_Static_assert((char)-1 < 0, "plain char is signed");
_Static_assert(sizeof(wchar_t) == 2 && (wchar_t)-1 > 0, "wchar_t is unsigned short");
struct a { char c; long long l; };
_Static_assert(sizeof(struct a) == 16 && offsetof(struct a, l) == 8 && _Alignof(struct a) == 8, "ll after char at 8");
struct b { char c; short s; char d; };
_Static_assert(sizeof(struct b) == 6 && offsetof(struct b, s) == 2 && offsetof(struct b, d) == 4, "short at 2");
struct c { char c; double d; };
_Static_assert(sizeof(struct c) == 16 && offsetof(struct c, d) == 8, "double at 8");
struct d { char x; char y[3]; short z; };
_Static_assert(sizeof(struct d) == 6, "arrays");
struct e { unsigned a : 3; unsigned b : 5; unsigned c : 8; unsigned d : 16; };
_Static_assert(sizeof(struct e) == 4, "bit fields pack into one word");
struct f { char c; unsigned x : 9; };
_Static_assert(sizeof(struct f) == 4, "bit field of unsigned type aligns to 4");
struct __attribute__((packed)) g { char c; int i; };
_Static_assert(sizeof(struct g) == 5 && _Alignof(struct g) == 1, "packed");
_Static_assert(__builtin_types_compatible_p(__typeof__(sizeof(0)), unsigned int), "size_t is unsigned int");
_Static_assert(0x7fffffff + 0 > 0 && (unsigned)-1 == 4294967295u, "int");
_Static_assert(sizeof(1LL << 40) == 8 && sizeof(1L << 20) == 4, "constants");
"""


def test_type_sizes_alignments_and_struct_layout():
    clang(["-fsyntax-only", "-ffreestanding"], LAYOUT)


def test_a_wrong_assumption_is_caught():
    r = clang(["-fsyntax-only"], "_Static_assert(sizeof(long) == 8, \"x\");", check=False)
    assert r.returncode and "static assertion failed" in r.stderr


def test_ir_uses_the_backend_data_layout_and_triple():
    text = clang(["-S", "-emit-llvm", "-o", "-"], "int f(void){return 1;}").stdout
    assert 'target datalayout = "e-m:e-p:32:32-i8:8:32-i16:16:32-i64:64-f64:64-a:0:32-n32"' in text
    assert 'target triple = "aeon-unknown-unknown-elf"' in text


def test_driver_defaults_for_aeon():
    # frame pointers off, freestanding on, static relocation, no unwind tables unless asked
    text = clang(["-O1", "-S", "-emit-llvm", "-o", "-"], "int f(int x){return x+1;}").stdout
    assert '"frame-pointer"="all"' not in text and '"frame-pointer"' not in text
    assert "uwtable" not in text


def test_inline_asm_decision_operands_refused_empty_asm_accepted():
    # the target has no register constraints, so an asm statement with operands fails in the code generator
    r = clang(["-O1", "-c", "-o", "/dev/null"], 'int f(int x){ __asm__("nop" : "=r"(x) : "r"(x)); return x; }', check=False)
    assert r.returncode and "could not allocate output register" in r.stderr
    clang(["-O1", "-c", "-o", "/dev/null"], 'void g(void){ __asm__ volatile("" ::: "memory"); }')  # a compiler barrier needs no operand


def test_long_double_is_double():
    text = clang(["-O1", "-S", "-emit-llvm", "-o", "-"], "long double f(long double a, long double b){ return a + b; }").stdout
    assert "double @f(double" in text and "x86_fp80" not in text


def test_atomics_are_refused_with_a_diagnostic():
    r = clang(["-O1", "-c", "-o", "/dev/null"], "int f(int *p){ return __atomic_fetch_add(p, 1, 5); }", check=False)
    assert "exceeds the max lock-free size (0 bytes)" in r.stderr  # the front end warns
    assert r.returncode and "target supports atomics up to 0 bytes" in r.stderr  # the code generator refuses: no atomic instruction, no libcall table


def test_missing_board_is_a_clean_driver_error_but_syntax_checks_need_none():
    import subprocess
    from clang_run import CLANG
    r = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", "-S", "-o", "/dev/null", "-x", "c", "-"], input="int f(void){return 1;}", capture_output=True, text=True)
    assert r.returncode == 1 and "needs a board: pass -maeon-board=ID" in r.stderr
    assert "Stack dump" not in r.stderr and "PLEASE submit" not in r.stderr
    r = subprocess.run([str(CLANG), "-target", "aeon-unknown-elf", "-fsyntax-only", "-x", "c", "-"], input="int f(void){return 1;}", capture_output=True, text=True)
    assert r.returncode == 0
