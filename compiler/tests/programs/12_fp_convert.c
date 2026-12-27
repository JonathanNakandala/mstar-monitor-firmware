#include "m.h"
static NI float i2f(i32 a) { return (float)a; }
static NI float u2f(u32 a) { return (float)a; }
static NI double i2d(i32 a) { return (double)a; }
static NI double u2d(u32 a) { return (double)a; }
static NI double l2d(i64 a) { return (double)a; }
static NI double ul2d(u64 a) { return (double)a; }
static NI i32 f2i(float a) { return (i32)a; }
static NI u32 d2u(double a) { return (u32)a; }
static NI i32 d2i(double a) { return (i32)a; }
static NI i64 d2l(double a) { return (i64)a; }
static NI u64 d2ul(double a) { return (u64)a; }
static NI double f2d(float a) { return (double)a; }
static NI float d2f(double a) { return (float)a; }
void test(void) {
  u32 ints[] = { 0, 1, 0xFFFFFFFFu, 0x7FFFFFFFu, 0x80000000u, 16777217u, 123456789u, 0xFFFFFF00u };
  double ds[] = { 0.0, 0.5, -0.5, 1.5, -1.5, 2147483647.0, -2147483648.0, 123456.9999, 4294967295.0, 3e9, 1e18, -1e18, 1.8e19, 1e-5, 33554433.0 };
  float fs[] = { 0.0f, 1.9f, -1.9f, 1e9f, -1e9f, 16777216.0f, 3e-3f };
  u32 i;
  for (i = 0; i < 8; i++) {
    u32 a = V(ints[i]);
    emitf(i2f((i32)a)); emitf(u2f(a)); emitd(i2d((i32)a)); emitd(u2d(a)); emitd(l2d((i64)(i32)a * 100000)); emitd(ul2d((u64)a * 4294967311ull));
  }
  for (i = 0; i < 15; i++) {
    double d = ds[i];
    if (d < 2147483648.0 && d > -2147483649.0) { emit((u32)d2i(d)); }
    if (d >= 0.0 && d < 4294967296.0) { emit(d2u(d)); }
    if (d > -9.0e18 && d < 9.0e18) { emit64((u64)d2l(d)); }
    if (d >= 0.0 && d < 1.8e19) { emit64(d2ul(d)); }
    emitf(d2f(d));
  }
  for (i = 0; i < 7; i++) { emit((u32)f2i(fs[i])); emitd(f2d(fs[i])); }
}
