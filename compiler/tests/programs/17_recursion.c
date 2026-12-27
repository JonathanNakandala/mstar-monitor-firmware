#include "m.h"
static NI u32 fib(u32 n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }
static NI u32 ack(u32 m, u32 n) { return m == 0 ? n + 1 : (n == 0 ? ack(m - 1, 1) : ack(m - 1, ack(m, n - 1))); }
static NI u32 depth(u32 n, u32 acc) { char pad[32]; u32 i; for (i = 0; i < 32; i++) pad[i] = (char)(acc + i); return n == 0 ? (u32)pad[acc & 31] + acc : depth(n - 1, acc + (u32)pad[n & 31] + 1); }
static NI u64 fact(u32 n) { return n <= 1 ? 1 : n * fact(n - 1); }
void test(void) {
  emit(fib(V(20))); emit(ack(2, V(3))); emit(ack(3, V(3)));
  emit(depth(V(500), 1)); emit64(fact(V(15)));
}
