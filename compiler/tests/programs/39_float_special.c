#include "m.h"
static NI float fz(void) { volatile float z = 0.0f; return z; }
void test(void) {
  float z = fz(), one = 1.0f, inf = one / z, nan = z / z, nz = -z;
  emitf(inf); emitf(-inf); emit(nan != nan); emit(inf > 3e38f); emit(nz == z); emitf(nz); emitf(inf - inf == inf - inf ? 1.0f : 2.0f);
  { double dz = (double)z, di = 1.0 / dz, dn = dz / dz; emitd(di); emit(dn == dn); emit(di > 1e300); emitd(-dz); }
  { float big = 3e38f; emitf(big * 10.0f); emitf(1e-30f * 1e-30f); emitf(16777216.0f + 1.0f); emitf(0.1f + 0.2f); }
  { double d = 0.1 + 0.2; emitd(d); emit(d == 0.3); emitd(1e308 * 10.0); emitd(5e-324 / 2.0); }
}
