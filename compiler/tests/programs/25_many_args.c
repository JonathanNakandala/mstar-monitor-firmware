#include "m.h"
static NI u32 a7(u32 a, u32 b, u32 c, u32 d, u32 e, u32 f, u32 g) { return a + b * 2 + c * 3 + d * 4 + e * 5 + f * 6 + g * 7; }
static NI u32 a10(u32 a, u32 b, u32 c, u32 d, u32 e, u32 f, u32 g, u32 h, u32 i, u32 j) { return ((((a * 3 + b) * 3 + c) * 3 + d) * 3 + e) * 3 + f + g * 11 + h * 13 + i * 17 + j * 19; }
static NI u32 mixed(i8 a, i16 b, u32 c, i8 d, u16 e, u32 f, i8 g, i16 h, u8 i) { return (u32)a * 3 + (u32)b * 5 + c + (u32)d * 7 + e + f + (u32)g * 11 + (u32)h * 13 + i; }
static NI u64 wide(u32 a, u64 b, u32 c, u64 d, u32 e, u64 f, u32 g) { return a + b * 2 + c * 3 + d * 5 + e + f * 7 + g; }
static NI double dmix(u32 a, double b, u32 c, double d, float e, u32 f, double g, u32 h) { return a + b * 2 + c + d * 3 + e + f + g * 5 + h; }
static NI u32 pass(u32 a, u32 b, u32 c, u32 d, u32 e, u32 f, u32 g, u32 h) { return a7(h, g, f, e, d, c, b) + a; }
void test(void) {
  emit(a7(V(1), 2, 3, 4, 5, 6, V(7)));
  emit(a10(V(1), 2, 3, 4, 5, 6, 7, 8, 9, V(10)));
  emit(mixed((i8)V(0xF0), (i16)V(0x8001), V(0x12345), (i8)V(100), (u16)V(65000), V(77), (i8)V(0x80), (i16)V(0x7FFF), (u8)V(0xFF)));
  emit64(wide(V(1), V64(0x100000000ull), 3, V64(0x2FFFFFFFFull), 5, V64(7), 9));
  emitd(dmix(V(1), 2.5, 3, 4.25, 5.5f, 6, 7.125, V(8)));
  emit(pass(V(1), 2, 3, 4, 5, 6, 7, V(8)));
  emit(a7(a7(1, 2, 3, 4, 5, 6, 7), 2, a7(V(3), 3, 3, 3, 3, 3, 3), 4, 5, 6, a10(1, 1, 1, 1, 1, 1, 1, 1, 1, V(1))));
}
