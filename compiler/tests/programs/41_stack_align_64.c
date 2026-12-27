#include "m.h"
/* a local 64-bit object (alignment 8) in frames whose size is a multiple of 4 only: the ABI keeps r1 4-aligned */
static NI u64 local64(u32 a, u32 b) { volatile u64 t = ((u64)a << 32) | b; t += 5; return t; }
static NI double locald(u32 a) { volatile double d = (double)a; d = d * 2.0 + 1.0; return d; }
static NI u32 frame4(u32 a) { volatile u32 x = a; return x + 1; }   /* a frame of 4 bytes */
static NI u64 after4(u32 a) { return local64(a, frame4(a)); }
static NI u64 deep(u32 n) { u64 r; volatile u32 pad = n; r = n ? deep(n - 1) + pad : local64(n, 7); return r; }
void test(void) {
  emit64(local64(V(1), V(2))); emitd(locald(V(21))); emit64(after4(V(9))); emit64(deep(V(5)));
  { u64 q[3]; u32 i; for (i = 0; i < 3; i++) q[i] = V64(i + 1) * 0x100000001ull; emit64(q[0] + q[1] + q[2]); }
}
