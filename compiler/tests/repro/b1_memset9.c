/* Nine byte stores of alignment 1 once crashed the compiler. */
void fill9(char *d) { __builtin_memset(d, 0, 9); }
