#include "m.h"
static NI u32 shl(u32 a, u32 n) { return a << n; }
static NI u32 shr(u32 a, u32 n) { return a >> n; }
static NI i32 sar(i32 a, u32 n) { return a >> n; }
static NI u32 rotl(u32 a, u32 n) { return (a << (n & 31)) | (a >> ((32 - n) & 31)); }
void test(void) {
  u32 vals[] = { 0, 1, 0x80000000u, 0xFFFFFFFFu, 0x12345678u, 0x80000001u, 0x7FFFFFFFu, 0xDEADBEEFu };
  u32 i, n;
  for (i = 0; i < 8; i++) {
    u32 a = V(vals[i]);
    for (n = 0; n < 32; n++) { u32 s = V(n); emit(shl(a, s)); emit(shr(a, s)); emit((u32)sar((i32)a, s)); emit(rotl(a, s)); }
    emit(a << 1); emit(a << 8); emit(a << 31); emit(a >> 1); emit(a >> 16); emit(a >> 31);
    emit((u32)((i32)a >> 1)); emit((u32)((i32)a >> 7)); emit((u32)((i32)a >> 31));
  }
}
