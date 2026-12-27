#include "m.h"
/* a local array initialised from 64-bit constants (a copy of 40 bytes from the constant pool into a stack object of alignment 8) */
static NI u64 pick(u32 i) { u64 vals[] = { 1, 0x8000000000000000ull, 0xFFFFFFFFFFFFFFFFull, 0x123456789ABCDEF0ull, 0xFFFFFFFFull }; return vals[i % 5]; }
void test(void) { u32 i; for (i = 0; i < 5; i++) emit64(pick(V(i))); }
