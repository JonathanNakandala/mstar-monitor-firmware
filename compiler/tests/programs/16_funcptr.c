#include "m.h"
static NI u32 f_add(u32 a, u32 b) { return a + b; }
static NI u32 f_mul(u32 a, u32 b) { return a * b; }
static NI u32 f_xor(u32 a, u32 b) { return a ^ b; }
typedef u32 (*Op)(u32, u32);
typedef struct { const char *name; Op op; u32 bias; } Entry;
static const Entry table[] = { { "add", f_add, 1 }, { "mul", f_mul, 2 }, { "xor", f_xor, 3 } };
static NI u32 apply(Op o, u32 a, u32 b) { return o(a, b); }
static NI Op pick(u32 i) { return table[i % 3].op; }
static NI u32 fold(u32 (*f)(u32, u32), const u32 *p, u32 n, u32 init) { u32 i; for (i = 0; i < n; i++) init = f(init, p[i]); return init; }
static u32 (*volatile vp)(u32, u32) = f_mul;
void test(void) {
  u32 i, data[6] = { 3, 1, 4, 1, 5, 9 };
  for (i = 0; i < 6; i++) emit(apply(table[i % 3].op, V(i + 10), V(i * 3 + 1)) + table[i % 3].bias);
  for (i = 0; i < 3; i++) emit(fold(pick(i), data, 6, V(7)));
  emit(vp(6, 7)); vp = f_add; emit(vp(6, 7));
  { Op ops[3]; ops[0] = f_xor; ops[1] = f_add; ops[2] = f_mul; emit(ops[V(2)](5, 6)); emit(ops[V(0)](5, 6)); }
  emit(table[1].name[0]);
}
