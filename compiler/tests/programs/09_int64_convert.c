#include "m.h"
static NI i64 widen_s(i32 a) { return a; }
static NI u64 widen_u(u32 a) { return a; }
static NI u32 narrow(u64 a) { return (u32)a; }
static NI u64 mix(u32 a, i32 b, u64 c) { return a + (i64)b + c; }
static NI u64 sext8(i8 a) { return (u64)(i64)a; }
static NI u64 zext16(u16 a) { return a; }
void test(void) {
  u32 vals[] = { 0, 1, 0x7FFFFFFF, 0x80000000u, 0xFFFFFFFFu, 0x12345678u, 0xFFFF8000u };
  u32 i;
  for (i = 0; i < 7; i++) {
    u32 a = V(vals[i]);
    emit64((u64)widen_s((i32)a)); emit64(widen_u(a)); emit(narrow((u64)a << 4 | 5)); emit64(mix(a, (i32)a, V64(a * 0x100000001ull)));
    emit64(sext8((i8)a)); emit64(zext16((u16)a)); emit64((u64)(i64)(i16)a); emit64((u64)a * a); emit64((u64)(i64)(i32)a * (i32)a);
  }
}
