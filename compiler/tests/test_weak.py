"""A strong definition in another file takes the place of a weak one, for calls, addresses and data, also inside the file with the weak one.

The assembler once wrote the relocation against the section of a weak symbol, so its own file always used the weak definition.
"""
import subprocess

import aeon_run as ar
import clang_run as L
import pytest

pytestmark = pytest.mark.skipif(not L.available, reason="the target-aware clang, llc, lld or emu bare is absent")
LEVELS = ("O0", "Os", "O2")

USER = """
#define WEAK __attribute__((weak))
WEAK int fn(int a) { return a + 1; }
WEAK int word = 2;
WEAK const int table[4] = {3, 3, 3, 3};
WEAK short half = 4;
WEAK unsigned char byte = 5;
static int own(int a) { return a + 6; }
int alias(int a) WEAK __attribute__((alias("own")));
extern int absent(int a) WEAK;
extern int absent_word WEAK;
int (*pointer)(int) = fn;
int *address = &word;
int call(int a) { return fn(a) * 2; }
int tail(int a) { return fn(a); }
int branch(int a) { if (a > 50) return fn(a); return 0; }
int through(int a) { return pointer(a); }
int data(int a) { return word * 1000 + table[2] * 100 + half * 10 + byte + a; }
int data_address(int a) { return *address + a; }
int by_alias(int a) { return alias(a); }
int missing(int a) { return (absent ? absent(a) : 7) + (&absent_word ? absent_word : 8); }
"""
STRONG = """
int fn(int a) { return a + 101; }
int word = 12;
const int table[4] = {13, 13, 13, 13};
short half = 14;
unsigned char byte = 15;
int alias(int a) { return a + 106; }
int absent(int a) { return a + 107; }
int absent_word = 108;
"""
# function: its result for 100 with the weak definitions alone, and with the strong ones in the other file
RESULTS = {
    "call": (202, 402), "tail": (101, 201), "branch": (101, 201), "through": (101, 201), "data": (2445, 13555),
    "data_address": (102, 112), "by_alias": (106, 206), "missing": (15, 315),
}


def compile_c(tmp, name, text, level):
    src = tmp / f"{name}.c"
    src.write_text(text)
    r = L.cc(src, tmp / f"{name}.o", level)
    assert r.returncode == 0, r.stderr
    return tmp / f"{name}.o"


def result(tmp, objects, entry):
    return ar.run_vector_batch(tmp, ar.link_elf(tmp, objects, entry=entry), ["i32"], "i32", [(100,)])[0]


@pytest.mark.parametrize("level", LEVELS)
def test_the_strong_definition_is_used(level, tmp_path):
    user, strong = compile_c(tmp_path, "user", USER, level), compile_c(tmp_path, "strong", STRONG, level)
    links = {"alone": [user], "weak first": [user, strong], "strong first": [strong, user]}
    got = {(entry, link): result(tmp_path, objects, entry) for entry in RESULTS for link, objects in links.items()}
    want = {(entry, link): RESULTS[entry][link != "alone"] for entry in RESULTS for link in links}
    assert got == want


@pytest.mark.parametrize("level", LEVELS)
def test_a_weak_function_out_of_short_reach(level, tmp_path):
    """The two definitions are further apart than a 3 byte call reaches (128 KB)."""
    user = compile_c(tmp_path, "user", USER, level)
    strong = compile_c(tmp_path, "strong", 'const char gap[200000] __attribute__((section(".text.gap"), used)) = {1};\n' + STRONG, level)
    assert result(tmp_path, [user, strong], "call") == 402


def test_an_inline_function_in_two_cxx_files(tmp_path):
    """Both files have a COMDAT group for `twice`; the linker keeps one, and the other file must find it."""
    objects = []
    for name, other in (("a", "int b(int); extern \"C\" int f(int x) { return twice(x) + b(x); }"), ("b", "int b(int x) { return twice(x) + 1; }")):
        src = tmp_path / f"{name}.cc"
        src.write_text(f"inline int twice(int x) {{ static int calls; return x * 2 + 1000 * ++calls; }}\n{other}\n")
        r = subprocess.run([str(L.CLANG), *L.BASE, "-O0", "-ffreestanding", "-fno-exceptions", "-c", str(src), "-o", str(tmp_path / f"{name}.o")],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        objects.append(tmp_path / f"{name}.o")
    assert result(tmp_path, objects, "f") == 200 + 1000 + 200 + 2000 + 1
