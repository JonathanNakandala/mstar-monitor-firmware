#include "m.h"
typedef struct __attribute__((packed)) { u8 tag; u32 word; u16 half; u8 pad; u32 tail; } Pk;
typedef struct __attribute__((packed)) { u8 a; u64 q; } Pq;
static NI u32 rd(const Pk *p) { return p->word + p->half + p->tail; }
static NI void wr(Pk *p, u32 v) { p->word = v; p->half = (u16)(v >> 3); p->tail = ~v; }
void test(void) {
  Pk k; Pq q; u8 buf[16]; u32 i;
  k.tag = 9; wr(&k, V(0xA1B2C3D4u)); emit(rd(&k)); emit(k.word); emit(k.half); emit(k.tail); emit(sizeof k);
  q.a = 1; q.q = V64(0x0102030405060708ull); emit64(q.q); emit(sizeof q);
  for (i = 0; i < 16; i++) buf[i] = (u8)(V(i) * 17 + 3);
  { Pk *pp = (Pk *)(buf + 1); emit(pp->word); emit(pp->half); }
  { u32 w; __builtin_memcpy(&w, buf + 3, 4); emit(w); }
  { u16 h; __builtin_memcpy(&h, buf + 5, 2); emit(h); }
  { u64 d; __builtin_memcpy(&d, buf + 1, 8); emit64(d); }
}
