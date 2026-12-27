#include "m.h"
static NI u32 sw(u32 x) {
  switch (x) {
  case 0: return 100; case 1: return 211; case 2: return 322; case 3: return 433; case 4: return 544; case 5: return 655;
  case 6: return 766; case 7: return 877; case 8: return 988; case 9: return 1099; case 10: return 1200; case 11: return 1311;
  case 12: x += 5; break; case 13: x += 7; /* fallthrough */ case 14: x *= 3; break;
  default: return 0xDEAD;
  }
  return x;
}
static NI i32 neg(i32 x) { switch (x) { case -3: return 1; case -2: return 2; case -1: return 3; case 0: return 4; case 1: return 5; case 2: return 6; default: return -1; } }
static NI u32 chars(u8 c) { switch (c) { case 'a': case 'e': case 'i': case 'o': case 'u': return 1; case ' ': return 2; case '0': case '1': case '2': return 3; default: return 0; } }
void test(void) {
  u32 i;
  for (i = 0; i < 20; i++) emit(sw(V(i)));
  emit(sw(V(0xFFFFFFFFu)));
  for (i = 0; i < 9; i++) emit((u32)neg((i32)V(i) - 5));
  { const char *s = "the quick brown fox 012 jumps"; u32 n = 0; while (*s) n = n * 5 + chars((u8)*s++); emit(n); }
}
