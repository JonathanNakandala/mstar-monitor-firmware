/* Ours. Clang takes a function whose only parameter is `...` in C23 mode only. */
static int first(...) { return 0; }
int main(void) { return first(1); }
