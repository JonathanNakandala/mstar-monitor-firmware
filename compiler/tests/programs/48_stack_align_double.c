#include "m.h"
/* locals of alignment 8 (double, u64, a struct with them) next to odd-sized neighbours; the frame sizes and spill counts differ
 * per level and the harness runs every program at r1 = 0 and 4 modulo 8 */
typedef struct { double d; u64 n; } P;
static NI double scale(double x, u32 k) { volatile double t = x; volatile u32 pad[3]; pad[0] = k; pad[1] = k + 1; pad[2] = k + 2; return t * (double)pad[1]; }
static NI u64 mix(u64 a, u32 k) { volatile u64 t = a; volatile u32 odd = k; return (t << 3) ^ (u64)odd ^ (t >> 7); }
static NI P pair(u32 k) { volatile P p; p.d = (double)k; p.n = V64(0x8000000100000002ull) + k; return p; }
void test(void) {
  P p = pair(V(3)); double s = scale(1.5, V(4)); u64 m = mix(V64(0xA5A5A5A55A5A5A5Aull), V(9));
  emitd(p.d); emit64(p.n); emitd(s); emit64(m);
  { volatile double ds[3]; volatile u64 us[2]; ds[0] = 0.25; ds[1] = ds[0] * 8; ds[2] = ds[1] + s; us[0] = m; us[1] = us[0] + p.n; emitd(ds[2]); emit64(us[1]); }
}
