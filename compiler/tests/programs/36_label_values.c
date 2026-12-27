#include "m.h"
static NI u32 run(u32 sel) {
  static void *tab[] = { &&l0, &&l1, &&l2 };
  u32 r = 0;
  goto *tab[sel % 3];
l0: r += 1;
l1: r += 10;
l2: r += 100;
  return r;
}
void test(void) { emit(run(V(0))); emit(run(V(1))); emit(run(V(2))); }
