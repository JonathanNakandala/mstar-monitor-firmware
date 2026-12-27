#include "m.h"
static NI u64 add(u64 a, u64 b) { return a + b; }
static NI u64 sub(u64 a, u64 b) { return a - b; }
static NI u64 mul(u64 a, u64 b) { return a * b; }
static NI i64 imul(i64 a, i64 b) { return a * b; }
static NI u32 lt(u64 a, u64 b) { return a < b; }
static NI u32 slt(i64 a, i64 b) { return a < b; }
static NI u32 eq(u64 a, u64 b) { return a == b; }
void test(void) {
  u64 vals[] = { 0, 1, 0xFFFFFFFFull, 0x100000000ull, 0x7FFFFFFFFFFFFFFFull, 0x8000000000000000ull, 0xFFFFFFFFFFFFFFFFull, 0x123456789ABCDEF0ull, 0xFFFFFFFF00000001ull };
  u32 i, j;
  for (i = 0; i < 9; i++)
    for (j = 0; j < 9; j++) {
      u64 a = V64(vals[i]), b = V64(vals[j]);
      emit64(add(a, b)); emit64(sub(a, b)); emit64(mul(a, b)); emit64((u64)imul((i64)a, (i64)b));
      emit(lt(a, b)); emit(slt((i64)a, (i64)b)); emit(eq(a, b)); emit64(a & b); emit64(a | b); emit64(a ^ b); emit64(~a);
    }
  { u64 s = 0, k; for (k = 0; k < 200; k++) s += k * 0x100000001ull; emit64(s); }
  { i64 x = (i64)V64(-5); emit64((u64)(x * 3)); emit64((u64)(-x)); }
}
