#include "m.h"
static NI double add(double a, double b) { return a + b; }
static NI double mul(double a, double b) { return a * b; }
static NI double dv(double a, double b) { return a / b; }
static NI double sub(double a, double b) { return a - b; }
static NI u32 lt(double a, double b) { return a < b; }
static NI u32 eq(double a, double b) { return a == b; }
void test(void) {
  double vals[] = { 0.0, 1.0, -1.0, 0.5, 3.141592653589793, -2.5, 1e100, -1e-100, 9007199254740992.0, 1e-310, 123456.789 };
  u32 i, j;
  for (i = 0; i < 11; i++)
    for (j = 0; j < 11; j++) {
      double a = vals[i], b = vals[j];
      emitd(add(a, b)); emitd(sub(a, b)); emitd(mul(a, b)); emit(lt(a, b)); emit(eq(a, b));
      if (b != 0.0) emitd(dv(a, b));
    }
  { double s = 0; u32 k; for (k = 1; k <= 100; k++) s += 1.0 / (double)k; emitd(s); }
  { double x = 2.0, y = 1.0; u32 k; for (k = 0; k < 8; k++) y = (y + x / y) / 2; emitd(y); }
}
