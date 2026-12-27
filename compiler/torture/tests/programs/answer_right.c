/* Ours. Leaves main without a return, which means exit code 0. */
int square(int x) { return x * x; }
int main(void) {
    if (square(7) != 49)
        __builtin_abort();
}
