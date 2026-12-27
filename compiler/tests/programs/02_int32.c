#include "m.h"
void test(void) {
  u32 k;
  for (k = 0; k < 40; k++) {
    u32 a = V(k * 0x9E3779B1u + 7), b = V(k * 0x85EBCA6Bu + 0x80000000u);
    i32 sa = (i32)a, sb = (i32)b;
    emit(a + b); emit(a - b); emit(a * b); emit(a & b); emit(a | b); emit(a ^ b); emit(~a); emit(0u - a);
    emit((u32)(a < b)); emit((u32)(sa < sb)); emit((u32)(a >= b)); emit((u32)(sa >= sb)); emit((u32)(a == b)); emit((u32)(a != (b ^ (k & 1))));
    emit((u32)(sa > 0 ? sa : -sa));
    emit(a * 0x10001u + b * 10u + a * 3u);
    emit(a ? b : a);
    emit((a & 0xFFFF) * (b >> 16));
  }
}
