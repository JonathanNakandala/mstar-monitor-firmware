#include "m.h"
static u32 g[16] = { 1, 2, 3, 5, 8, 13, 21, 34 };
static NI u32 sum(const u32 *p, u32 n) { u32 s = 0, i; for (i = 0; i < n; i++) s = s * 3 + p[i]; return s; }
typedef struct { u8 tag; u16 w; u32 v; } Rec;
void test(void) {
  u32 loc[10], i, j;
  u8 bytes[13];
  i16 sh[7];
  u32 grid[4][5];
  Rec recs[5];
  for (i = 0; i < 10; i++) loc[i] = V(i * i + 1);
  emit(sum(loc, 10)); emit(sum(g, 16)); emit(sum(g + 4, 8));
  for (i = 0; i < 13; i++) bytes[i] = (u8)(V(i) * 37);
  for (i = 0; i < 13; i += 4) emit(bytes[i] | (bytes[i + 1 < 13 ? i + 1 : 0] << 8));
  for (i = 0; i < 7; i++) sh[i] = (i16)(V(i) * 9000 - 20000);
  for (i = 0; i < 7; i++) emit((u32)(i32)sh[i]);
  for (i = 0; i < 4; i++) for (j = 0; j < 5; j++) grid[i][j] = V(i * 10 + j);
  for (i = 0; i < 4; i++) { u32 s = 0; for (j = 0; j < 5; j++) s += grid[i][j] * (j + 1); emit(s); }
  for (i = 0; i < 5; i++) { recs[i].tag = (u8)(V(i) + 200); recs[i].w = (u16)(i * 4321); recs[i].v = i * 0x01010101u; }
  for (i = 0; i < 5; i++) emit(recs[i].tag + recs[i].w + recs[i].v);
  { u32 *p = &loc[2], *q = &loc[9]; emit((u32)(q - p)); emit(*(p + 3)); emit((u32)(p < q)); emit(p[-1] + q[-2]); }
  { const char *s = "hello"; u32 n = 0; while (s[n]) n++; emit(n); }
}
