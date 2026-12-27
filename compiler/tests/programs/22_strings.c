#include "m.h"
static NI u32 len(const char *s) { u32 n = 0; while (s[n]) n++; return n; }
static NI u32 hash(const char *s) { u32 h = 5381; while (*s) h = h * 33 + (u8)*s++; return h; }
static const char *names[] = { "alpha", "beta", "", "gamma delta", "tab\there", "nl\n", "q\"uote", "back\\slash", "\x41\102\x43", "hi\0hidden" };
void test(void) {
  u32 i;
  for (i = 0; i < 10; i++) emit(len(names[i]) * 1000 + (hash(names[i]) & 0xFFF));
  emit(sizeof "hello"); emit(sizeof(names) / sizeof(*names)); emit((u32)"abc"[1]); emit((u32)(u8)"\xFF"[0]); emit((u32)"hi\0hidden"[4]);
  { const char *a = "same", *b = "same"; emit(len(a) == len(b)); }
  emit(hash("The quick brown fox"));
  { char buf[16]; u32 k; for (k = 0; k < 15; k++) buf[k] = "0123456789abcdef"[(k * 7) & 15]; buf[15] = 0; emit(hash(buf)); }
}
