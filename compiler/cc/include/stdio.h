/* Text output of the free-standing library. There are no files and there is no input. */
#ifndef AEON_STDIO_H
#define AEON_STDIO_H

#include <stdarg.h>
#include <stddef.h>

int putchar(int c);
int puts(const char *s);
/* %d %i %u %x %c %s %%, a width, a leading 0, l and ll. No floating point. */
int printf(const char *format, ...) __attribute__((format(printf, 1, 2)));
int vprintf(const char *format, va_list args) __attribute__((format(printf, 1, 0)));

#endif
