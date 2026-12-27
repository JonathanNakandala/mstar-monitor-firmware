#include "m.h"
typedef struct { u32 w[8]; } Mid;      /* 32 bytes, alignment 4: copied inline in eight words */
typedef struct { u32 w[3]; } Tri;
static NI Mid mk(u32 s) { Mid b; u32 i; for (i = 0; i < 8; i++) b.w[i] = s * (i + 1); return b; }
static NI u32 sum(Mid b) { u32 i, s = 0; for (i = 0; i < 8; i++) s = s * 3 + b.w[i]; return s; }
static NI Tri tri(u32 a) { Tri t; t.w[0] = a; t.w[1] = a * 2; t.w[2] = a * 3; return t; }
void test(void) { Mid a = mk(V(7)), b; Tri t = tri(V(5)), u; b = a; b.w[3] = 0; emit(sum(a)); emit(sum(b)); u = t; u.w[1] = 9; emit(t.w[1] + u.w[1] + u.w[2]); { Mid arr[3]; arr[0] = a; arr[1] = mk(2); arr[2] = arr[1]; emit(sum(arr[0]) ^ sum(arr[2])); } }
