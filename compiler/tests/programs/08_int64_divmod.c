#include "m.h"
static NI u64 ud(u64 a, u64 b) { return a / b; }
static NI u64 um(u64 a, u64 b) { return a % b; }
static NI i64 sd(i64 a, i64 b) { return a / b; }
static NI i64 sm(i64 a, i64 b) { return a % b; }
void test(void) {
  static const u64 vals[] = { 0, 1, 12345, 0xFFFFFFFFull, 0x100000000ull, 0x123456789ABCDEF0ull, 0x7FFFFFFFFFFFFFFFull, 0xFFFFFFFFFFFFFFFFull };
  static const u64 divs[] = { 1, 3, 10, 0xFFFFFFFFull, 0x100000001ull, 0x7FFFFFFFFFFFFFFFull };
  u32 i, j;
  for (i = 0; i < 8; i++)
    for (j = 0; j < 6; j++) {
      u64 a = V64(vals[i]), b = V64(divs[j]);
      emit64(ud(a, b)); emit64(um(a, b));
      emit64((u64)sd((i64)a, (i64)b)); emit64((u64)sm((i64)a, (i64)b));
      emit64((u64)sd(-(i64)(a >> 1), (i64)b)); emit64((u64)sm(-(i64)(a >> 1), (i64)b));
    }
}
