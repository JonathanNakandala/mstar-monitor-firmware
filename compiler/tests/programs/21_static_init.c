#include "m.h"
typedef struct { u32 a; u8 b[3]; i16 c; const char *s; } Cfg;
static u32 zeroed[8];
static u32 inited = 0x1234;
static const u32 ctab[] = { 10, 20, 30, 40 };
static Cfg cfg = { 7, { 1, 2, 3 }, -9, "abc" };
static Cfg cfgs[3] = { { 1, { 0 }, 0, "x" }, { 2, { 9, 9, 9 }, 5, "yy" } };
static const u32 *ptrs[] = { &ctab[0], &ctab[2], &inited };
static double dtab[3] = { 1.5, -2.25, 1e10 };
static float ftab[2] = { 0.1f, 3.0f };
static u64 big = 0x1122334455667788ull;
static char text[] = "init";
static NI u32 counter(void) { static u32 c = 100; return c++; }
void test(void) {
  u32 i, s = 0;
  for (i = 0; i < 8; i++) s += zeroed[i];
  emit(s); emit(inited); inited++; emit(inited);
  for (i = 0; i < 4; i++) emit(ctab[i]);
  emit(cfg.a); emit(cfg.b[2]); emit((u32)(i32)cfg.c); emit((u32)cfg.s[1]);
  for (i = 0; i < 3; i++) emit(cfgs[i].a + cfgs[i].b[1] + (u32)(i32)cfgs[i].c + (cfgs[i].s ? (u32)cfgs[i].s[0] : 0));
  emit(*ptrs[0] + *ptrs[1] + *ptrs[2]);
  emitd(dtab[0] + dtab[1] + dtab[2]); emitf(ftab[0]); emitf(ftab[1]); emit64(big);
  emit(sizeof text); text[0] = 'X'; emit((u32)text[0] + (u32)text[3]);
  emit(counter()); emit(counter()); emit(counter());
}
