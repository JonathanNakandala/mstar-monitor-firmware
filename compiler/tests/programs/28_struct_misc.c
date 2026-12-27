#include "m.h"
typedef struct { u32 x, y; } P;
typedef struct { P a, b; u8 tag; } Q;
typedef struct { u8 n; u32 v[3]; } W;
static NI P mk(u32 x, u32 y) { P p; p.x = x; p.y = y; return p; }
static NI P swap(P p) { P r; r.x = p.y; r.y = p.x; return r; }
static NI Q nest(P a, P b) { Q q; q.a = a; q.b = b; q.tag = (u8)(a.x + b.y); return q; }
static NI u32 sumq(Q q) { return q.a.x + q.a.y * 3 + q.b.x * 5 + q.b.y * 7 + q.tag; }
static NI W grow(W w) { w.n++; w.v[w.n % 3] += 100; return w; }
static NI u32 eqp(P a, P b) { return a.x == b.x && a.y == b.y; }
void test(void) {
  P p = mk(V(3), V(4)), r = swap(p);
  Q q = nest(p, r), q2 = q;
  W w, w2;
  emit(r.x); emit(r.y); emit(sumq(q)); q2.a.x = 99; emit(sumq(q)); emit(sumq(q2)); emit(eqp(p, r)); emit(eqp(p, swap(swap(p))));
  w.n = 1; w.v[0] = 1; w.v[1] = 2; w.v[2] = 3; w2 = grow(w); emit(w.n + w.v[2]); emit(w2.n + w2.v[0] + w2.v[1] * 10 + w2.v[2] * 100);
  { P arr[4]; u32 i, s = 0; for (i = 0; i < 4; i++) arr[i] = mk(i, i * i); for (i = 0; i < 4; i++) s += arr[i].x * 10 + arr[i].y; emit(s); arr[1] = arr[3]; emit(arr[1].y); }
  { union { u32 w; u8 b[4]; u16 h[2]; } u; u.w = V(0x11223344); emit(u.b[0]); emit(u.b[3]); emit(u.h[1]); }
  { enum { A1 = 5, B1 = 70000, C1 = -3 } e = (V(1) ? B1 : A1); emit((u32)e); emit((u32)C1); emit(sizeof e); }
}
