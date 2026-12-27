/* Text output and exit through the two ports of the emulator. No monitor has these ports. */
#include <board.h>
#include <stdio.h>
#include <stdlib.h>

int putchar(int c) {
    *(volatile unsigned char *)AEON_CONSOLE_PORT = (unsigned char)c;
    return (unsigned char)c;
}

int puts(const char *s) {
    while (*s) putchar(*s++);
    putchar('\n');
    return 0;
}

void exit(int status) {
    *(volatile int *)AEON_EXIT_PORT = status;
    for (;;) {}
}
