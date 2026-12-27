/* Memory and string routines, written for this project from the C standard.
 *
 * Shape: a word-at-a-time fast path, entered only when the pointers allow aligned 32-bit accesses, and a byte loop for everything else
 * (heads, tails, odd alignments). The aligned paths read whole aligned words, so a string routine may read up to three bytes past
 * the terminator inside the aligned word that holds it; an aligned word never crosses a page or a region edge, so this is as safe as
 * the byte loop on any memory that is mapped at word granularity (all of this chip's memory is). Overlapping copies: memcpy is
 * not defined for them; the word loop reads a word and stores it before the next read, so a copy to a LOWER address of an
 * overlapping region still gives the memmove result (not promised, and tested only as a regression guard).
 *
 * Size matters: memlib.s has the same routines in assembly, small enough to take the place of the firmware's own.
 */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define ONES 0x01010101u
#define HIGHS 0x80808080u
/* a nonzero result means at least one byte of w is zero (exact for "is there a zero byte", not for which one) */
#define HAS_ZERO(w) (((w) - ONES) & ~(w) & HIGHS)

void *memcpy(void *dst, const void *src, u32 n) {
    u8 *d = dst;
    const u8 *s = src;
    if (n > 15 && (((u32)d | (u32)s) & 3) == 0) {
        u32 *wd = (u32 *)d;
        const u32 *ws = (const u32 *)s;
        do {
            wd[0] = ws[0];
            wd[1] = ws[1];
            wd[2] = ws[2];
            wd[3] = ws[3];
            wd += 4;
            ws += 4;
            n -= 16;
        } while (n > 15);
        while (n > 3) {
            *wd++ = *ws++;
            n -= 4;
        }
        d = (u8 *)wd;
        s = (const u8 *)ws;
    }
    while (n--) *d++ = *s++;
    return dst;
}

u32 strlen(const char *s) {
    const char *p = s;
    while ((u32)p & 3) {
        if (!*p) return (u32)(p - s);
        p++;
    }
    const u32 *w = (const u32 *)p;
    while (!HAS_ZERO(*w)) w++;
    p = (const char *)w;
    while (*p) p++;
    return (u32)(p - s);
}

char *strcpy(char *dst, const char *src) {
    char *d = dst;
    const char *s = src;
    if ((((u32)d | (u32)s) & 3) == 0) {
        u32 *wd = (u32 *)d;
        const u32 *ws = (const u32 *)s;
        while (!HAS_ZERO(*ws)) *wd++ = *ws++;
        d = (char *)wd;
        s = (const char *)ws;
    }
    while ((*d++ = *s++)) {}
    return dst;
}

int memcmp(const void *a, const void *b, u32 n) {
    const u8 *p = a, *q = b;
    if (n > 3 && (((u32)p | (u32)q) & 3) == 0) {
        const u32 *wp = (const u32 *)p, *wq = (const u32 *)q;
        while (n > 3 && *wp == *wq) {
            wp++;
            wq++;
            n -= 4;
        }
        p = (const u8 *)wp;
        q = (const u8 *)wq;
    }
    while (n--) {
        if (*p != *q) return *p - *q;
        p++;
        q++;
    }
    return 0;
}

void *memset(void *dst, int c, u32 n) {
    u8 *p = dst;
    while (n--) *p++ = (u8)c;
    return dst;
}
