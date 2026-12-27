/* A loop with two ways out once crashed the compiler at -O1, -Os and -O2. */
unsigned f(unsigned n) {
  for (;;) {
    if (n == 0) return 1;
    if (n == 1) return 0;
    n -= 2;
  }
}
