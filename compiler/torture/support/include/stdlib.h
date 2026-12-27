/* A small stdlib.h for the torture tests: declarations only. A function that our runtime does not have
 * shows up as a link error with its name. */
#ifndef TORTURE_STDLIB_H
#define TORTURE_STDLIB_H
#include <stddef.h>
#define EXIT_SUCCESS 0
#define EXIT_FAILURE 1
#define RAND_MAX 0x7fffffff
_Noreturn void abort(void);
_Noreturn void exit(int);
void *malloc(size_t);
void *calloc(size_t, size_t);
void *realloc(void *, size_t);
void free(void *);
int abs(int);
long labs(long);
long long llabs(long long);
int atoi(const char *);
int rand(void);
void srand(unsigned);
void qsort(void *, size_t, size_t, int (*)(const void *, const void *));
#endif
