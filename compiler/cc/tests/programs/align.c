#include <stdarg.h>
#include <stdio.h>
/* _Alignas on local variables. Every function is entered with the stack pointer at different distances from a multiple
 * of 64, because shift() moves it by 4 bytes a level. */
#define NOINLINE __attribute__((noinline))
typedef struct { _Alignas(16) char c[20]; } Wide;
typedef struct { _Alignas(8) long long x; int y; } Pair;

static volatile unsigned bad;
static volatile int sink;

/* The mask comes from outside, so that the compiler cannot answer from what it assumes about the pointer. */
static NOINLINE void check(const volatile void *p, volatile unsigned align, int line)
{
    if ((unsigned)p & (align - 1)) {
        printf("line %d: not aligned to %u\n", line, align);
        bad++;
    }
}
static NOINLINE int many(int a, int b, int c, int d, int e, int f, int g, int h, int i)
{
    return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g + 8 * h + 9 * i;
}

static NOINLINE int leaf(int a)
{
    _Alignas(8) volatile char b[3] = { 1, 2, 3 };
    return ((unsigned)b & 7) + b[0] + b[1] + b[2] + a;
}

/* Arguments on the stack, one of them changed, values that live across calls, and a call with stack arguments. */
static NOINLINE int stack_args(int a, int b, int c, int d, int e, int f, int g, int h, int i, long long j)
{
    _Alignas(8) char one[5];
    _Alignas(32) int two[3];
    int s = 0;
    one[0] = (char)a;
    two[2] = i;
    check(one, 8, __LINE__);
    check(two, 32, __LINE__);
    h += a;
    for (int k = 0; k < 3; k++)
        s += many(a, b, c, d, e, f, g, h, i) + k * (a ^ b) + two[2] + one[0];
    return s + h + (int)(j >> 32) + (int)j;
}

static NOINLINE int variadic(int n, ...)
{
    _Alignas(64) char buf[7];
    va_list ap;
    int s = 0;
    check(buf, 64, __LINE__);
    va_start(ap, n);
    while (n--)
        s = s * 3 + va_arg(ap, int);
    va_end(ap);
    return s;
}

static NOINLINE Wide by_value(Wide w, Pair p)
{
    Wide r = w;
    check(&w, 16, __LINE__);
    check(&r, 16, __LINE__);
    check(&p, 8, __LINE__);
    r.c[19] = (char)(w.c[19] + p.y + (int)p.x);
    return r;
}

static inline __attribute__((always_inline)) int inlined(int a)
{
    _Alignas(16) char b[4] = { (char)a };
    check(b, 16, __LINE__);
    return b[0];
}
static NOINLINE int calls_inlined(int a) { return inlined(a) + many(a, a, a, a, a, a, a, a, a); }

static NOINLINE int same_type(int a)
{
    _Alignas(8) long long x = a;   /* the type has this alignment by itself; asking for it must still count */
    check(&x, 8, __LINE__);
    return (int)x;
}

static NOINLINE void all(int depth)
{
    Wide w = { "0123456789" };
    Pair p = { 5, 6 };
    w.c[19] = 7;
    printf("%d %d %d %d %d %d %d\n", leaf(depth), stack_args(1, 2, 3, 4, 5, 6, 7, 8, depth, 0x100000002ll),
           variadic(8, 1, 2, 3, 4, 5, 6, 7, depth), by_value(w, p).c[19], by_value(w, p).c[9], calls_inlined(depth), same_type(depth));
}

static NOINLINE void shift(int depth)
{
    volatile int pad[1];
    pad[0] = depth;
    all(depth);
    if (depth)
        shift(depth - 1);
    sink = pad[0];
}

int main(void)
{
    shift(17);
    return bad != 0;
}
