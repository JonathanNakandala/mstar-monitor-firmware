"""The small C library (compiler/runtime/memlib.c, libc_extra.c, memfill.s), compiled by our clang and run in `emu bare`, compared with the C
library of this computer: every overlap and alignment of short copies, and many short strings.
"""
import subprocess

import pytest

import clang_run as L

pytestmark = pytest.mark.skipif(not L.available, reason="the target-aware clang, llc, lld or emu bare is absent")
ar = L.ar

HARNESS = r'''
typedef unsigned char u8; typedef unsigned int u32;
void *memmove(void *, const void *, unsigned); void *memcpy(void *, const void *, unsigned); void *memset(void *, int, unsigned);
int memcmp(const void *, const void *, unsigned); unsigned strlen(const char *); int strcmp(const char *, const char *); char *strcat(char *, const char *);
static u32 fnv(const u8 *p, u32 n, u32 h) { u32 i; for (i = 0; i < n; i++) h = (h ^ p[i]) * 16777619u; return h; }
static int sgn(int x) { return (x > 0) - (x < 0); }
u32 go(void) {
  u8 buf[80]; u32 d, s, n, i, h = 2166136261u;
  for (d = 0; d < 12; d++) for (s = 0; s < 12; s++) for (n = 0; n < 40; n++) {      /* every overlap shape and alignment pair, word and byte paths */
    for (i = 0; i < 80; i++) buf[i] = (u8)(i * 13 + 7);
    memmove(buf + 8 + d, buf + 8 + s, n);
    h = fnv(buf, 80, h);
  }
  { char a[24], b[24]; u32 x, y, k;
    for (x = 0; x < 6; x++) for (y = 0; y < 6; y++) for (k = 0; k < 5; k++) {
      u32 i2;
      for (i2 = 0; i2 < x; i2++) a[i2] = (char)('a' + (i2 + k) % 2); a[x] = 0;
      for (i2 = 0; i2 < y; i2++) b[i2] = (char)('a' + i2 % 2 + (k == 4 && i2 == y - 1 ? 130 : 0)); b[y] = 0;
      h = h * 31 + (u32)sgn(strcmp(a, b));
      strcat(a, b); h = h * 31 + strlen(a) + (u32)sgn(memcmp(a, b, y < x ? y : x));
    }
  }
  return h;
}
'''


def test_memmove_strcmp_strcat_match_the_host_libc(tmp_path):
    src = tmp_path / "h.c"
    src.write_text(HARNESS)
    for level in ("Os", "O1", "O2"):
        r = L.cc(src, tmp_path / f"h{level}.o", level, ["-w"])
        assert r.returncode == 0, L.reason(r.stderr)
    host = tmp_path / "hh.c"
    host.write_text(HARNESS + '\n#include <stdio.h>\nint main(void){ printf("%u\\n", go()); return 0; }\n')
    subprocess.run(["clang", "-w", "-O1", str(host), "-o", str(tmp_path / "host")], check=True)
    want = int(subprocess.run([str(tmp_path / "host")], capture_output=True, text=True, check=True).stdout)
    libs = L.libc_objs(tmp_path)
    assert libs
    import json
    for level in ("Os", "O1", "O2"):
        elf = ar.link_elf(tmp_path, [tmp_path / f"h{level}.o", *libs, ar.runtime_obj()], entry="go")
        (tmp_path / "v.json").write_text(json.dumps(ar.vector_doc([], [()])))
        for sp in (0x800000, 0x7FFFFC):
            out = subprocess.run([str(ar.EMU), "bare", str(elf), "--vectors", str(tmp_path / "v.json"), "--sp", hex(sp), "--max-insns", "400000000"],
                                 capture_output=True, text=True)
            assert out.returncode == 0, out.stderr[-200:]
            assert json.loads(out.stdout)["vectors"][0]["r3"] == want, (level, hex(sp))


def test_the_runtime_objects_define_all_eight_routines_and_need_nothing(tmp_path):
    """The three objects (memlib.c, libc_extra.c, memfill.s) define memcpy memset memcmp strlen strcpy memmove strcmp strcat and have no undefined symbol
    (no libc, no helper)."""
    libs = L.libc_objs(tmp_path)
    assert libs and len(libs) == 3
    defined = ""
    for o in libs:
        defined += subprocess.run([str(L.NM), "--defined-only", str(o)], capture_output=True, text=True).stdout
        und = subprocess.run([str(L.NM), "--undefined-only", str(o)], capture_output=True, text=True).stdout.strip()
        assert not und, (o.name, und)
    for sym in ("memcpy", "memset", "memcmp", "strlen", "strcpy", "memmove", "strcmp", "strcat"):
        assert f" T {sym}" in defined, sym
