#include "m.h"
/* the C routines of the runtime that are not in memlib.c (memmove, strcmp, strcat); our own prototypes (no libc headers) */
void *memmove(void *, const void *, unsigned);
int strcmp(const char *, const char *);
char *strcat(char *, const char *);
unsigned strlen(const char *);
static int sgn(int x) { return (x > 0) - (x < 0); }
void test(void) {
  unsigned char buf[48]; u32 i, k;
  for (k = 0; k < 4; k++) {                       /* overlapping moves up and down, aligned and not */
    for (i = 0; i < 48; i++) buf[i] = (unsigned char)(V(i) * 5 + 1);
    memmove(buf + 1 + k, buf + 0, 30);
    emit(buf[0] + buf[1 + k] * 3 + buf[30 + k] * 7 + buf[31 + k]);
    for (i = 0; i < 48; i++) buf[i] = (unsigned char)(V(i) * 3 + 2);
    memmove(buf + 0, buf + 2 + k, 33);
    emit(buf[0] + buf[1] * 3 + buf[32] * 7 + buf[33] + buf[34 + k]);
  }
  { char a[40], b[40];
    a[0] = 0; strcat(a, "abc"); strcat(a, "defgh"); emit((u32)strlen(a));
    b[0] = 'a'; b[1] = 'b'; b[2] = 'c'; b[3] = 'd'; b[4] = 'e'; b[5] = 'f'; b[6] = 'g'; b[7] = 'h'; b[8] = 0;
    emit((u32)sgn(strcmp(a, b)));
    b[7] = 'i'; emit((u32)sgn(strcmp(a, b))); emit((u32)sgn(strcmp(b, a)));
    b[7] = 'h'; b[8] = 'x'; b[9] = 0; emit((u32)sgn(strcmp(a, b))); b[3] = (char)200; emit((u32)sgn(strcmp(a, b)));
  }
}
