#include "m.h"
#include <stdarg.h>
static NI u32 vsum(u32 n, ...) { va_list ap; u32 s = 0; va_start(ap, n); while (n--) s = s * 7 + va_arg(ap, u32); va_end(ap); return s; }
static NI u64 vll(u32 n, ...) { va_list ap; u64 s = 0; va_start(ap, n); while (n--) s = s * 3 + va_arg(ap, u64); va_end(ap); return s; }
static NI double vd(u32 n, ...) { va_list ap; double s = 0; va_start(ap, n); while (n--) s = s * 2 + va_arg(ap, double); va_end(ap); return s; }
static NI u32 vmix(const char *f, ...) {
  va_list ap; u32 h = 0; va_start(ap, f);
  for (; *f; f++) {
    if (*f == 'i') h = h * 31 + va_arg(ap, u32);
    else if (*f == 'l') { u64 v = va_arg(ap, u64); h = h * 31 + (u32)v + (u32)(v >> 32); }
    else if (*f == 'd') { double d = va_arg(ap, double); union { double d; u32 u[2]; } x; x.d = d; h = h * 31 + x.u[0] + x.u[1]; }
    else if (*f == 'p') h = h * 31 + (u32)(*va_arg(ap, const char **))[0];
  }
  va_end(ap); return h;
}
static NI u32 inner(u32 n, va_list ap) { u32 s = 0; while (n--) s += va_arg(ap, u32) * (n + 1); return s; }
static NI u32 outer(u32 n, ...) { va_list ap; u32 r; va_start(ap, n); r = inner(n, ap); va_end(ap); return r; }
void test(void) {
  const char *str = "Qz";
  emit(vsum(0)); emit(vsum(3, V(1), V(2), V(3))); emit(vsum(8, V(1), 2, 3, 4, 5, 6, 7, V(8))); emit(vsum(12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12));
  emit64(vll(3, V64(0x100000001ull), (u64)5, V64(0xFFFFFFFFFFull))); emit64(vll(5, 1ull, 2ull, 3ull, 4ull, 5ull));
  emitd(vd(3, 1.5, 2.25, 4.0)); emitd(vd(4, 1.0, 2.0, 3.0, 4.0));
  emit(vmix("ilidp", V(7), V64(0x200000003ull), 11, 2.5, &str)); emit(vmix("diild", 1.25, 9, 8, 3.5e10, 0.1));
  emit(outer(4, V(1), 2, 3, 4)); emit(outer(7, 1, 2, 3, 4, 5, 6, 7));
}
