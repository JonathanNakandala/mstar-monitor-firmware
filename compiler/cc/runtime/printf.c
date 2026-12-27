/* A small printf: %d %i %u %x %c %s %%, a field width (padded with spaces, or with zeros after a 0), and l or ll
 * before d, i, u and x. Any other conversion is printed as it is written and takes no argument. */
#include <stdarg.h>
#include <stdio.h>

static int put_padded(const char *s, int len, int width, char pad) {
    int n = 0;
    if (pad == '0' && *s == '-') { /* the sign goes before the zeros */
        putchar(*s++);
        len--;
        width--;
        n++;
    }
    for (; width > len; width--, n++) putchar(pad);
    for (; len > 0; len--, n++) putchar(*s++);
    return n;
}

/* Writes the digits backwards from `end`; returns the first one. */
static char *digits(char *end, unsigned long long v, unsigned base) {
    while (v >> 32) { /* 64-bit division only while it is needed */
        *--end = "0123456789abcdef"[v % base];
        v /= base;
    }
    unsigned w = (unsigned)v;
    do {
        *--end = "0123456789abcdef"[w % base];
        w /= base;
    } while (w);
    return end;
}

int vprintf(const char *format, va_list args) {
    char buffer[24]; /* the longest number is 20 characters */
    char *const end = buffer + sizeof buffer;
    int n = 0;
    for (const char *f = format; *f; f++) {
        if (*f != '%') {
            putchar(*f);
            n++;
            continue;
        }
        const char *start = f++;
        char pad = ' ';
        int width = 0, longs = 0;
        if (*f == '0') {
            pad = '0';
            f++;
        }
        while (*f >= '0' && *f <= '9') width = width * 10 + (*f++ - '0');
        while (*f == 'l' && longs < 2) {
            longs++;
            f++;
        }
        const char *text;
        int len;
        if (*f == 'd' || *f == 'i') {
            long long v = longs == 2 ? va_arg(args, long long) : va_arg(args, int);
            char *p = digits(end, v < 0 ? 0 - (unsigned long long)v : (unsigned long long)v, 10);
            if (v < 0) *--p = '-';
            text = p;
            len = (int)(end - p);
        } else if (*f == 'u' || *f == 'x') {
            unsigned long long v = longs == 2 ? va_arg(args, unsigned long long) : va_arg(args, unsigned);
            text = digits(end, v, *f == 'x' ? 16 : 10);
            len = (int)(end - text);
        } else if (*f == 'c' && !longs) {
            buffer[0] = (char)va_arg(args, int);
            text = buffer;
            len = 1;
            pad = ' ';
        } else if (*f == 's' && !longs) {
            text = va_arg(args, const char *);
            if (!text) text = "(null)";
            for (len = 0; text[len]; len++) {}
            pad = ' ';
        } else if (*f == '%' && f == start + 1) {
            text = f;
            len = 1;
        } else { /* not known: print it as written */
            text = start;
            len = (int)(f - start) + (*f != 0);
            width = 0;
            pad = ' ';
        }
        n += put_padded(text, len, width, pad);
        if (!*f) break;
    }
    return n;
}

int printf(const char *format, ...) {
    va_list args;
    va_start(args, format);
    int n = vprintf(format, args);
    va_end(args);
    return n;
}
