/* The library routines that memlib.c does not have: memmove, strcmp, strcat. Written for this project from the C standard.
 * Link with memlib.c (memcpy, memset, memcmp, strlen, strcpy); the code generator calls memcpy, memmove and memset by name for a copy
 * or fill that is too long to expand inline. Freestanding, no libc header. */
typedef unsigned int u32;
typedef unsigned char u8;

/* Overlap-safe copy: forward when the destination is below the source (or the regions are disjoint), backward otherwise. Whole words move only
 * when both pointers are word aligned; every other case is the byte loop (heads and tails of a word run included). */
void *memmove(void *dst, const void *src, u32 n) {
    u8 *d = dst;
    const u8 *s = src;
    if ((u32)d <= (u32)s || (u32)d >= (u32)s + n) {
        if (n > 3 && (((u32)d | (u32)s) & 3) == 0) {
            u32 *wd = (u32 *)d;
            const u32 *ws = (const u32 *)s;
            while (n > 3) {
                *wd++ = *ws++;
                n -= 4;
            }
            d = (u8 *)wd;
            s = (const u8 *)ws;
        }
        while (n--)
            *d++ = *s++;
    } else {
        d += n;
        s += n;
        if (n > 3 && (((u32)d | (u32)s) & 3) == 0) {
            u32 *wd = (u32 *)d;
            const u32 *ws = (const u32 *)s;
            while (n > 3) {
                *--wd = *--ws;
                n -= 4;
            }
            d = (u8 *)wd;
            s = (const u8 *)ws;
        }
        while (n--)
            *--d = *--s;
    }
    return dst;
}

int strcmp(const char *a, const char *b) {
    const u8 *x = (const u8 *)a, *y = (const u8 *)b;
    while (*x && *x == *y) {
        x++;
        y++;
    }
    return (int)*x - (int)*y;
}

char *strcat(char *dst, const char *src) {
    char *d = dst;
    while (*d)
        d++;
    while ((*d++ = *src++) != 0)
        ;
    return dst;
}
