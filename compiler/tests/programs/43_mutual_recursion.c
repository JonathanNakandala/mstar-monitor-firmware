#include "m.h"
/* two functions calling each other: after inlining, a loop with two return exits */
static u32 is_odd(u32 n);
static NI u32 is_even(u32 n) { return n == 0 ? 1 : is_odd(n - 1); }
static u32 is_odd(u32 n) { return n == 0 ? 0 : is_even(n - 1); }
static NI u32 parity2(u32 n) { for (;;) { if (n == 0) return 1; if (n == 1) return 0; n -= 2; } }
void test(void) { emit(is_even(V(101))); emit(is_even(V(200))); emit(parity2(V(77))); emit(parity2(V(1000))); }
