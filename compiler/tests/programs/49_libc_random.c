#include "m.h"
/* seeded random operations of the runtime's C routines (memcpy, memmove, memset, memcmp, strcmp, strcat, strlen) on small buffers; the running checksum
 * is emitted every few operations. It is compared with the C library of this computer. */
void *memset(void *, int, unsigned);
void *memcpy(void *, const void *, unsigned);
void *memmove(void *, const void *, unsigned);
int memcmp(const void *, const void *, unsigned);
unsigned strlen(const char *);
int strcmp(const char *, const char *);
char *strcat(char *, const char *);
static u32 st;
static NI u32 rnd(void) { st = st * 1664525u + 1013904223u; return st >> 8; }
static int sgn(int x) { return (x > 0) - (x < 0); }
static NI u32 sum(const u8 *p, u32 n) { u32 i, h = 2166136261u; for (i = 0; i < n; i++) h = (h ^ p[i]) * 16777619u; return h; }
void test(void) {
  u8 a[112], b[112]; char s[64], t[64];
  u32 i, it, h = 0;
  st = V(12345);
  for (i = 0; i < 112; i++) { a[i] = (u8)rnd(); b[i] = (u8)(rnd() >> 3); }
  for (it = 0; it < 400; it++) {
    u32 op = rnd() % 7, o1 = rnd() % 48, o2 = rnd() % 48, n = rnd() % 60;
    switch (op) {
    case 0: memmove(a + o1, a + o2, n); break;
    case 1: memcpy(a + o1, b + o2, n); break;
    case 2: memset(b + o1, (int)(rnd() & 0xFF), n); break;
    case 3: h = h * 31 + (u32)sgn(memcmp(a + o1, b + o2, n)); break;
    case 4: memmove(b + o1, b + o2, n); break;
    case 5: {
      u32 la = rnd() % 20, lb = rnd() % 20;
      for (i = 0; i < la; i++) s[i] = (char)('a' + rnd() % 3);
      s[la] = 0;
      for (i = 0; i < lb; i++) t[i] = (char)('a' + rnd() % 3);
      t[lb] = 0;
      h = h * 31 + (u32)sgn(strcmp(s, t));
      strcat(s, t);
      h = h * 31 + (u32)strlen(s) + (u32)sgn(strcmp(s, t));
      break;
    }
    default: memmove(a + o1, a + o2, n); h = h * 7 + a[o1 + n / 2]; break;
    }
    if (it % 25 == 24) { emit(sum(a, 112)); emit(sum(b, 112)); emit(h); }
  }
}
