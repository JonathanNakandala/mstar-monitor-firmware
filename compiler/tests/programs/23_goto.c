#include "m.h"
static NI u32 collatz(u32 n) {
  u32 steps = 0;
loop:
  if (n == 1) goto done;
  if (n & 1) { n = 3 * n + 1; goto count; }
  n >>= 1;
count:
  steps++;
  goto loop;
done:
  return steps;
}
static NI u32 nested(u32 n) {
  u32 i, j, acc = 0;
  for (i = 0; i < n; i++)
    for (j = 0; j < n; j++) {
      if (i * j > 40) goto out;
      if ((i + j) % 3 == 0) continue;
      acc += i * 10 + j;
    }
out:
  return acc;
}
static NI u32 retry(u32 x) { u32 tries = 0; again: tries++; x = x * 5 + 3; if ((x & 7) != 1 && tries < 30) goto again; return x + tries; }
void test(void) { u32 i; for (i = 1; i < 30; i += 4) emit(collatz(V(i + 1))); emit(nested(V(12))); emit(nested(V(5))); emit(retry(V(2))); emit(retry(V(77))); }
