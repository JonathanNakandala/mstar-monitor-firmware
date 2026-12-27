/* Start-up code for the torture tests, and the two functions nearly every test uses: abort and exit.
 * The addresses are test ports of the emulator board. No monitor has them. */
#define EXIT_PORT (*(volatile int *)0xA0FF0004)

int main(int argc, char **argv);

/* The first store to the exit port ends the run, so the loop is never reached. */
__attribute__((noreturn)) void exit(int code) {
    EXIT_PORT = code;
    for (;;)
        ;
}

/* 134 is what a shell shows for a program that called abort. */
__attribute__((noreturn)) void abort(void) {
    exit(134);
}

void _start(void) {
    static char *none[1];
    exit(main(0, none));
}
