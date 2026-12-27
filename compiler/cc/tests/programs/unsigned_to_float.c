#include <stdio.h>
/* unsigned int to float rounds to nearest, ties to even. Prints the bits of each result. */
static unsigned bits(float f)
{
    union { float f; unsigned u; } v = { f };
    return v.u;
}

int main(void)
{
    static const unsigned values[] = { 0x80000080u, 0x80000081u, 0x80000180u, 0xe21ce681u, 0xffffff7fu, 0xffffff80u,
                                       0xffffffffu, 0x7fffffffu, 0x01000001u, 0x01000003u, 1u, 0u };
    volatile unsigned u = 0x80000081;
    if ((float)u != 0x1.000002p31f)
        return 1;
    for (unsigned i = 0; i < sizeof values / sizeof values[0]; i++) {
        u = values[i];
        printf("%08x\n", bits((float)u));
    }
    return 0;
}
