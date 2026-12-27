/* What a program needs from the start-up code and the library: .data, .bss, 64-bit and floating point arithmetic,
 * the string functions, recursion and calls through pointers. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int in_data = 1234;
static volatile char odd_size[3];
static volatile int in_bss[1000];
static const char *const names[] = {"zero", "one", "two"};
static volatile long long big = 1000000007LL * 1000003LL;
static volatile float quarter = 0.25f;
static volatile double tenth = 0.1;

static int fibonacci(int n) { return n < 2 ? n : fibonacci(n - 1) + fibonacci(n - 2); }
static int twice(int n) { return 2 * n; }

int main(void) {
    int sum = 0;
    for (unsigned i = 0; i < sizeof in_bss / sizeof *in_bss; i++) sum |= in_bss[i];
    for (unsigned i = 0; i < sizeof odd_size; i++) sum |= odd_size[i];
    printf("data %d bss %d\n", in_data, sum);
    printf("%lld %lld %lld\n", big / 1000003LL, big % 1000000LL, big * -3);
    printf("%d %d\n", (int)(quarter * 10.0f + 0.5f), (int)(tenth * 3.0 * 1000.0));
    char text[32];
    strcpy(text, names[1]);
    strcat(text, names[2]);
    printf("%s %u %d %d\n", text, strlen(text), strcmp("abc", "abd"), memcmp("same", "same", 4));
    memset(text, '-', 8);
    memmove(text + 1, "abcd", 4);
    memcpy(text + 6, "xy", 3);
    puts(text);
    int (*volatile call)(int) = twice;
    printf("%d %d\n", fibonacci(15), call(21));
    exit(7);
}
