#include "m.h"
static u32 data[8] = { 10, 20, 30, 40, 50, 60, 70, 80 };
static NI u32 by_ref(u32 *a, u32 *b) { u32 t = *a; *a = *b + 1; *b = t + 2; return *a + *b; }
static NI void inc_all(u32 **pp, u32 n) { u32 i; for (i = 0; i < n; i++) (*pp)[i]++; }
void test(void) {
  u32 a = V(5), b = V(9), i, *p = data;
  emit(by_ref(&a, &b)); emit(a); emit(b);
  inc_all(&p, 8); for (i = 0; i < 8; i++) emit(data[i]);
  { u8 *bp = (u8 *)data; emit(bp[0]); emit(bp[5]); emit((u32)(bp + 7 - (u8 *)data)); }
  { u32 **pp = &p; emit(**pp); (*pp) += 3; emit(*p); emit((u32)(p - data)); }
  { void *v = &a; *(u32 *)v = 777; emit(a); }
  { char c = (char)V(0x80); u32 *q = (u32 *)(void *)data; emit((u32)c); emit(q[2]); emit((u32)(q + 8 - q)); }
  { const u32 *lo = data, *hi = data + 8; u32 s = 0; while (lo < hi) s += *lo++; emit(s); }
  { u16 *hp = (u16 *)data; emit(hp[1]); emit(hp[3]); }
}
