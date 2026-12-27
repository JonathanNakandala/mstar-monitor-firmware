#include "m.h"
static u32 trace;
static NI u32 t(u32 v) { trace = trace * 10 + v; return v; }
void test(void) {
  u32 i = V(0), a;
  a = t(0) && t(1); emit(a); emit(trace); trace = 0;
  a = t(1) || t(2); emit(a); emit(trace); trace = 0;
  a = t(1) && t(2) && t(0) && t(3); emit(a); emit(trace); trace = 0;
  a = (t(0) || t(0)) ? t(7) : t(8); emit(a); emit(trace); trace = 0;
  a = (t(5), t(6)); emit(a); emit(trace); trace = 0;
  { u32 x = V(5); u32 y = x++ + 10; u32 z = ++x * 2; emit(y); emit(z); emit(x); }
  { int k, s = 0; for (k = 0, i = 10; k < i; k += 2, i--) s += (int)(k * i); emit((u32)s); }
  { u32 v = V(3); v += v * 2; v <<= 2; v ^= 0xFF; v %= 17; emit(v); }
  { u32 c = V(0); emit(c ? 10 : c == 0 ? 20 : 30); emit(!c); emit(!!V(55)); emit(-(-V(4))); }
}
