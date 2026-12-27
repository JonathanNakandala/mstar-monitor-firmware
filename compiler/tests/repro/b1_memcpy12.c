/* A copy of more than eight memory operations once crashed the compiler at every level.
 * A 12 byte copy of alignment 1 is twelve byte moves; a 40 byte copy of alignment 4 is ten word moves. */
void copy12(char *d, const char *s) { __builtin_memcpy(d, s, 12); }
