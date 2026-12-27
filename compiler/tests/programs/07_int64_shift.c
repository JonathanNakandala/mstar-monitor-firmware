#include "m.h"
static NI u64 shl(u64 a, u32 n) { return a << n; }
static NI u64 shr(u64 a, u32 n) { return a >> n; }
static NI i64 sar(i64 a, u32 n) { return a >> n; }
void test(void) {
  static const u64 vals[] = { 1, 0x8000000000000000ull, 0xFFFFFFFFFFFFFFFFull, 0x123456789ABCDEF0ull, 0x00000000FFFFFFFFull };
  u32 i, n;
  for (i = 0; i < 5; i++) {
    u64 a = V64(vals[i]);
    for (n = 0; n < 64; n++) { u32 s = V(n); emit64(shl(a, s)); emit64(shr(a, s)); emit64((u64)sar((i64)a, s)); }
    emit64(a << 3); emit64(a << 32); emit64(a << 40); emit64(a >> 3); emit64(a >> 32); emit64(a >> 45); emit64((u64)((i64)a >> 33));
  }
}
