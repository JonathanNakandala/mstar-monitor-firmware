#include "m.h"
static NI u32 sw(u32 x) {
  switch (x) {
  case 1: return 11; case 100: return 22; case 1000: return 33; case 10000: return 44; case 100000: return 55;
  case 0x7FFFFFFF: return 66; case 0x80000000u: return 77; case 0xFFFFFFFFu: return 88; case 12345678: return 99;
  default: return 0;
  }
}
static NI u32 big(u32 x) {
  switch (x & 0xFF) {
  case 3: return 1; case 9: return 2; case 27: return 3; case 81: return 4; case 243: return 5; case 7: return 6;
  case 14: return 7; case 28: return 8; case 56: return 9; case 112: return 10; case 224: return 11; case 193: return 12; default: return x >> 8;
  }
}
void test(void) {
  u32 keys[] = { 0, 1, 99, 100, 101, 999, 1000, 10000, 100000, 100001, 0x7FFFFFFF, 0x80000000u, 0xFFFFFFFFu, 12345678, 12345679 }, i;
  for (i = 0; i < 15; i++) emit(sw(V(keys[i])));
  for (i = 0; i < 300; i += 7) emit(big(V(i * 0x101)));
}
