#include "m.h"
static NI u32 d(u32 a, u32 b) { return a / b; }
static NI u32 m(u32 a, u32 b) { return a % b; }
void test(void) {
  u32 vals[] = { 0, 1, 2, 7, 100, 255, 65535, 65536, 123456789, 0x7FFFFFFF, 0x80000000u, 0xFFFFFFFEu, 0xFFFFFFFFu, 0xDEADBEEFu };
  u32 divs[] = { 1, 2, 3, 7, 10, 255, 1000, 65537, 0x7FFFFFFF, 0x80000000u, 0xFFFFFFFFu };
  u32 i, j;
  for (i = 0; i < sizeof vals / sizeof vals[0]; i++) {
    u32 a = V(vals[i]);
    for (j = 0; j < sizeof divs / sizeof divs[0]; j++) { u32 b = V(divs[j]); emit(d(a, b)); emit(m(a, b)); }
    emit(a / 3); emit(a / 10); emit(a % 10); emit(a / 16); emit(a % 16); emit(a / 1000); emit(a % 1000); emit(a / 0x10001u);
  }
}
