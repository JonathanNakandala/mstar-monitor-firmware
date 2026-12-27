#include "m.h"
typedef struct { u32 w[16]; } Big;
typedef struct { u8 b[37]; } Odd;
static NI Big mk(u32 s) { Big b; u32 i; for (i = 0; i < 16; i++) b.w[i] = s * (i + 1); return b; }
static NI u32 sum(Big b) { u32 i, s = 0; for (i = 0; i < 16; i++) s = s * 3 + b.w[i]; return s; }
void test(void) {
  Big a = mk(V(7)), b;
  Odd o1, o2;
  u32 i;
  b = a; b.w[3] = 0; emit(sum(a)); emit(sum(b));
  for (i = 0; i < 37; i++) o1.b[i] = (u8)(V(i) * 11);
  o2 = o1; o2.b[36] ^= 0xFF; emit(o1.b[36]); emit(o2.b[36]); emit(o2.b[0] + o2.b[17]);
  { Big arr[3]; arr[0] = a; arr[1] = mk(2); arr[2] = arr[1]; emit(sum(arr[0]) ^ sum(arr[2])); }
}
