#include "m.h"
static NI float add(float a, float b) { return a + b; }
static NI float mul(float a, float b) { return a * b; }
static NI float dv(float a, float b) { return a / b; }
static NI float sub(float a, float b) { return a - b; }
static NI u32 lt(float a, float b) { return a < b; }
static NI u32 eq(float a, float b) { return a == b; }
void test(void) {
  float vals[] = { 0.0f, 1.0f, -1.0f, 0.5f, 3.14159274f, -2.5f, 1e10f, -1e-10f, 16777216.0f, 1e-40f, 123456.789f };
  u32 i, j;
  for (i = 0; i < 11; i++)
    for (j = 0; j < 11; j++) {
      float a = vals[i], b = vals[j];
      emitf(add(a, b)); emitf(sub(a, b)); emitf(mul(a, b)); emit(lt(a, b)); emit(eq(a, b));
      if (b != 0.0f) emitf(dv(a, b));
    }
  { float s = 0; u32 k; for (k = 1; k <= 100; k++) s += 1.0f / (float)k; emitf(s); }
  emitf(-vals[3]); emitf(vals[4] * 2.0f);
}
