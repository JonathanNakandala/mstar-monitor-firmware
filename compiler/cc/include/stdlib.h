/* The free-standing library has no malloc. */
#ifndef AEON_STDLIB_H
#define AEON_STDLIB_H

#include <stddef.h>

#define EXIT_SUCCESS 0
#define EXIT_FAILURE 1

_Noreturn void exit(int status);

#endif
