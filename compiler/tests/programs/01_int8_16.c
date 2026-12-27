#include "m.h"
static NI i8 add8(i8 a, i8 b) { return (i8)(a + b); }
static NI u8 mul8(u8 a, u8 b) { return (u8)(a * b); }
static NI i16 sub16(i16 a, i16 b) { return (i16)(a - b); }
static NI u16 shl16(u16 a, u32 n) { return (u16)(a << n); }
static NI i32 ext(i8 a) { return a; }
static NI u32 zext(u8 a) { return a; }
void test(void) {
  u32 k;
  for (k = 0; k < 24; k++) {
    u32 a = V(k * 0x4F + 0x7B), b = V(k * 0x35 + 0x90);
    emit((u32)(i32)add8((i8)a, (i8)b));
    emit(mul8((u8)a, (u8)b));
    emit((u32)(i32)sub16((i16)(a * 977), (i16)(b * 31)));
    emit(shl16((u16)(a * 257), k % 16));
    emit((u32)ext((i8)b));
    emit(zext((u8)b));
    emit((u32)((i8)a < (i8)b));
    emit((u32)((u8)a < (u8)b));
    emit((u32)(i32)(i16)(u16)(a << 9));
    emit((u32)((u8)(a + 200) > (u8)a));
    { i8 c = (i8)a; c = (i8)(c + 100); c = (i8)(c + 100); emit((u32)(i32)c); }
    { u16 s = (u16)a; s = (u16)(s * s); emit(s); }
  }
}
