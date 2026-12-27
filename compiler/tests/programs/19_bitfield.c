#include "m.h"
typedef struct { u32 a : 3; u32 b : 5; u32 c : 8; u32 d : 16; } B1;
typedef struct { i32 s : 4; u32 u : 4; i32 t : 12; } B2;
typedef struct { u8 x : 1; u8 y : 1; u8 z : 6; u16 w : 10; u32 r; } B3;
typedef struct { u32 a : 31; u32 b : 2; u32 c : 1; } B4;
void test(void) {
  B1 b1; B2 b2; B3 b3; B4 b4; u32 i;
  b1.a = V(5); b1.b = V(0x1F); b1.c = V(0xA5); b1.d = V(0xBEEF);
  emit(b1.a); emit(b1.b); emit(b1.c); emit(b1.d); emit(sizeof b1);
  b1.a = V(9); emit(b1.a); emit(b1.b);
  b2.s = (i32)V(0xFFFFFFFDu); b2.u = V(0x1B); b2.t = (i32)V(0x800); emit((u32)b2.s); emit(b2.u); emit((u32)b2.t); emit(sizeof b2);
  b2.s += 7; emit((u32)b2.s);
  b3.x = 1; b3.y = V(3); b3.z = V(0x7F); b3.w = V(0x3FF); b3.r = 0x12345678; emit(b3.x); emit(b3.y); emit(b3.z); emit(b3.w); emit(b3.r); emit(sizeof b3);
  b4.a = V(0x7FFFFFFFu); b4.b = V(3); b4.c = V(1); emit(b4.a); emit(b4.b); emit(b4.c); emit(sizeof b4);
  for (i = 0; i < 20; i++) { b1.a = (b1.a + i) & 7; b1.c = (u8)(b1.c * 3 + b1.a); }
  emit(b1.a); emit(b1.c);
  { union { B1 s; u32 w; } u; u.w = 0; u.s.a = 1; u.s.b = 2; u.s.c = 3; u.s.d = 4; emit(u.w); }
  { union { B2 s; u32 w; } u; u.w = 0; u.s.s = -1; u.s.u = 9; u.s.t = 0x155; emit(u.w); }
}
