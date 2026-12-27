/* A 64-bit local in a frame whose r1 is only 4-aligned. The compiler once wrote the address of the high word as `r1 | 4`, which is right only
 * when r1 is a multiple of 8, so both halves landed on the same word. Run it with `--sp 0x7FFFFC` to see the difference. */
typedef unsigned long long u64;
u64 f(u64 a) {
  volatile u64 t = a;
  return t;
}
