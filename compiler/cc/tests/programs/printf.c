#include <stdio.h>

int main(void) {
    int n = printf("%d %i %u %x|%c|%s|%%\n", -42, 7, 4000000000u, 0xbeefu, 'A', "text");
    printf("%d\n", n);
    printf("%d %d %x\n", -2147483647 - 1, 2147483647, 0xffffffffu);
    printf("%lld %llu %llx\n", -9223372036854775807LL - 1, 18446744073709551615ULL, 0x123456789abcdefULL);
    printf("%lld %ld %lu\n", 5LL, -5L, 5UL);
    printf("[%5d][%05d][%2d][%05x][%6s][%3c]\n", -42, -42, 12345, 0xabu, "ab", 'z');
    printf("[%s][%s]\n", "", (const char *)0);
    /* the seventh and later words are passed on the stack */
    printf("%d %lld %d %lld %d %s\n", 1, 2LL, 3, 4LL, 5, "six");
    puts("puts");
    putchar('!');
    putchar('\n');
    return 0;
}
