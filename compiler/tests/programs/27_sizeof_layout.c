#include "m.h"
#include <stddef.h>
/* host: skip (the host ABI has 8-byte pointers and long) */
typedef struct { char a; int b; char c; } S1;
typedef struct { char a; short b; char c; } S2;
typedef struct { char a; long long b; char c; } S3;
typedef struct { double d; char c; } S4;
typedef struct { char c[5]; short s; } S5;
typedef struct { void *p; char c; } S6;
typedef union { char c; short s; long long l; } U1;
typedef struct { char a; float f; double d; } S7;
typedef struct { char a; S3 s; } S8;
#define A(T) ((u32)__alignof__(T))
void test(void) {
  emit(sizeof(char)); emit(sizeof(short)); emit(sizeof(int)); emit(sizeof(long)); emit(sizeof(long long)); emit(sizeof(void *)); emit(sizeof(float)); emit(sizeof(double)); emit(sizeof(long double));
  emit(sizeof(size_t)); emit(sizeof(ptrdiff_t)); emit(sizeof(wchar_t)); emit((u32)((wchar_t)-1 > 0)); emit((u32)((char)-1 < 0));
  emit(sizeof(S1)); emit(sizeof(S2)); emit(sizeof(S3)); emit(sizeof(S4)); emit(sizeof(S5)); emit(sizeof(S6)); emit(sizeof(U1)); emit(sizeof(S7)); emit(sizeof(S8));
  emit(A(char)); emit(A(short)); emit(A(int)); emit(A(long long)); emit(A(float)); emit(A(double)); emit(A(S3)); emit(A(S4)); emit(A(U1)); emit(A(S8));
  emit((u32)offsetof(S1, b)); emit((u32)offsetof(S1, c)); emit((u32)offsetof(S3, b)); emit((u32)offsetof(S3, c)); emit((u32)offsetof(S4, c)); emit((u32)offsetof(S5, s)); emit((u32)offsetof(S7, d)); emit((u32)offsetof(S8, s));
  { long long x; char c; short s; emit(((u32)(size_t)&x) & 3); (void)c; (void)s; }
}
