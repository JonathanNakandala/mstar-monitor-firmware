#include "m.h"
static NI i32 d(i32 a, i32 b) { return a / b; }
static NI i32 m(i32 a, i32 b) { return a % b; }
void test(void) {
  i32 vals[] = { 0, 1, -1, 7, -7, 100, -100, 123456789, -123456789, 2147483647, -2147483647 - 1, 65535, -65536, 3, -3, 10, -10 };
  i32 divs[] = { 1, -1, 2, -2, 3, -3, 7, 10, -10, 1000, 65536, 2147483647, -2147483647 - 1 + 1 };
  u32 i, j;
  for (i = 0; i < sizeof vals / sizeof vals[0]; i++) {
    i32 a = (i32)V((u32)vals[i]);
    for (j = 0; j < sizeof divs / sizeof divs[0]; j++) {
      i32 b = (i32)V((u32)divs[j]);
      if (a == -2147483647 - 1 && b == -1) continue;
      emit((u32)d(a, b)); emit((u32)m(a, b));
    }
    emit((u32)(a / 3)); emit((u32)(a / -7)); emit((u32)(a / 10)); emit((u32)(a % 10)); emit((u32)(a / 16)); emit((u32)(a % 16)); emit((u32)(a / -8)); emit((u32)(a / 1000));
  }
}
