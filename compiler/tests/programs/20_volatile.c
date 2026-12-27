#include "m.h"
static volatile u32 reg[4];
static volatile u8 vb[8];
static NI u32 rd2(volatile u32 *p) { return *p + *p; }
static NI void wr3(volatile u32 *p, u32 v) { *p = v; *p = v + 1; *p = v + 2; }
void test(void) {
  u32 i;
  for (i = 0; i < 4; i++) reg[i] = V(i * 0x11111111u);
  emit(rd2(&reg[1])); emit(reg[3]); wr3(&reg[0], V(100)); emit(reg[0]);
  for (i = 0; i < 8; i++) vb[i] = (u8)(V(i) + 250);
  { u32 s = 0; for (i = 0; i < 8; i++) s = s * 3 + vb[i]; emit(s); }
  { volatile u32 x = V(5); x += 3; x *= 2; emit(x); x++; ++x; emit(x--); emit(x); }
  { volatile u16 h = (u16)V(0xFFFF); h = (u16)(h + 2); emit(h); }
}
