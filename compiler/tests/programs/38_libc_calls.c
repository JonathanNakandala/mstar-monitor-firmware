#include "m.h"
/* our own prototypes: the freestanding clang has no libc headers */
void *memset(void *, int, unsigned);
void *memcpy(void *, const void *, unsigned);
int memcmp(const void *, const void *, unsigned);
unsigned strlen(const char *);
char *strcpy(char *, const char *);
void test(void) {
  char a[40], b[40]; u32 i;
  memset(a, V(0x41), 33); a[33] = 0; emit((u32)strlen(a)); emit((u32)a[32]);
  for (i = 0; i < 40; i++) b[i] = (char)(V(i) + 1);
  memcpy(a, b, 40); emit((u32)memcmp(a, b, 40)); a[20] ^= 4; emit((u32)(memcmp(a, b, 40) != 0));
  emit((u32)a[3] + (u32)a[10]);
  { char s[16]; strcpy(s, "abcdef"); emit((u32)strlen(s)); emit((u32)memcmp(s, "abcdeg", 6) < 0); }
}
