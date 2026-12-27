#include "m.h"
static NI u32 vla(u32 n) { u32 a[n], i, s = 0; for (i = 0; i < n; i++) a[i] = i * n; for (i = 0; i < n; i++) s += a[i] ^ i; return s; }
void test(void) { emit(vla(V(10))); emit(vla(V(33))); }
