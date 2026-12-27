#include "m.h"
/* results above 8 bytes travel through a hidden pointer that the callee also returns in r3; chains of such calls, a call whose
 * result is passed on at once, and a value built in place */
typedef struct { u32 w[5]; } S5;
typedef struct { u32 a; u32 b; u32 c; u32 d; } S4;
static NI S5 gen(u32 s) { S5 r; u32 i; for (i = 0; i < 5; i++) r.w[i] = s * (i + 3); return r; }
static NI S5 twist(S5 x) { S5 r; u32 i; for (i = 0; i < 5; i++) r.w[i] = x.w[4 - i] ^ (i * 17u); return r; }
static NI S4 mk4(u32 a, u32 b) { S4 r; r.a = a; r.b = b; r.c = a + b; r.d = a * b; return r; }
static NI u32 fold5(S5 x) { return x.w[0] + 3 * x.w[1] + 5 * x.w[2] + 7 * x.w[3] + 11 * x.w[4]; }
static NI S4 pass4(S4 s) { s.a += 1; return s; }
void test(void) {
  S5 a = gen(V(4)), b = twist(twist(a));
  S4 q = pass4(pass4(mk4(V(6), V(7))));
  emit(fold5(a)); emit(fold5(b)); emit(fold5(twist(gen(V(2)))));
  emit(q.a); emit(q.b); emit(q.c); emit(q.d);
}
