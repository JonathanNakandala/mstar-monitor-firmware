#include "m.h"
typedef int (*Cmp)(const void *, const void *);
static NI int cmp_u32(const void *a, const void *b) { u32 x = *(const u32 *)a, y = *(const u32 *)b; return x < y ? -1 : x > y; }
static NI int cmp_rev(const void *a, const void *b) { return cmp_u32(b, a); }
static NI void isort(u32 *p, u32 n, Cmp c) { u32 i, j, t; for (i = 1; i < n; i++) { t = p[i]; for (j = i; j > 0 && c(&t, &p[j - 1]) < 0; j--) p[j] = p[j - 1]; p[j] = t; } }
void test(void) {
  u32 a[20], i;
  for (i = 0; i < 20; i++) a[i] = (V(i) * 2654435761u) >> 20;
  isort(a, 20, cmp_u32); for (i = 0; i < 20; i += 3) emit(a[i]);
  isort(a, 20, cmp_rev); for (i = 0; i < 20; i += 3) emit(a[i]);
}
