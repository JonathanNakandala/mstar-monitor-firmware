#include "m.h"
void test(void) {
  u32 i, j, s = V(0);
  for (i = 0; i < 200000; i++) s += i ^ (s >> 3);
  emit(s);
  { u64 t = V64(1); for (i = 0; i < 50000; i++) t = t * 6364136223846793005ull + 1442695040888963407ull; emit64(t); }
  { u32 a = 0; for (i = 0; i < 300; i++) for (j = 0; j < 300; j++) a += (i * j) & 0xFF; emit(a); }
  { u32 x = V(12345); for (i = 0; i < 100000; i++) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; } emit(x); }
  { u32 c = 0; i = V(0); while (i < 100000) { i += 3; if (i % 7 == 0) c++; } emit(c); }
  { u32 d = V(0); do { d += 7; } while (d < 70000); emit(d); }
}
