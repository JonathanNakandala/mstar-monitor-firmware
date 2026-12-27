#include "m.h"
/* structs with 64-bit and double members (aligned to 8): by value, returned (hidden pointer past 8 bytes), copied, in arrays and as locals */
typedef struct { u8 tag; u64 big; u8 tail; } A;      /* 24 bytes */
typedef struct { double d; u8 c; } B;                /* 16 bytes */
typedef struct { u32 x; u64 y; u32 z; u64 w; } C;    /* 32 bytes */
static NI A mkA(u32 s) { A a; a.tag = (u8)s; a.big = ((u64)s << 33) | (s * 7u); a.tail = (u8)(s + 1); return a; }
static NI u64 useA(A a) { return a.big + a.tag + a.tail; }
static NI B mkB(u32 s) { B b; b.d = (double)s * 0.5; b.c = (u8)s; return b; }
static NI C mkC(u32 s) { C c; c.x = s; c.y = (u64)s * 0x100000001ull; c.z = ~s; c.w = c.y ^ 0xFEDCBA9876543210ull; return c; }
static NI u64 sumC(C c) { return c.x + c.y + c.z + c.w; }
void test(void) {
  A a = mkA(V(9)), arr[3];
  B b = mkB(V(5));
  C c = mkC(V(3)), d;
  volatile u64 vu = V64(0x0123456789ABCDEFull);
  volatile double vd = 2.5;
  emit(sizeof(A)); emit(sizeof(B)); emit(sizeof(C)); emit(__builtin_offsetof(C, w));
  emit64(useA(a)); emit64(sumC(c));
  d = c; d.w += 1; emit64(sumC(d)); emit64(sumC(c));
  arr[0] = a; arr[1] = mkA(2); arr[2] = arr[1]; emit64(useA(arr[0]) + useA(arr[2]));
  emitd(b.d + vd); emit(b.c);
  emit64(vu + 1);
  { volatile u64 t[3]; t[0] = V64(1); t[1] = t[0] << 40; t[2] = t[1] + vu; emit64(t[2]); }
}
