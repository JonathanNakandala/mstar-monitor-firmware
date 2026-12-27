/* Shared by the programs in this folder.
 * Each program defines `void test(void)` and reports every observable value through emit(): the harness supplies
 * emit() and the entry (console port and exit port in `emu bare`; printf on this computer). */
#ifndef M_H
#define M_H
typedef unsigned char u8;
typedef signed char i8;
typedef unsigned short u16;
typedef short i16;
typedef unsigned int u32;
typedef int i32;
typedef unsigned long long u64;
typedef long long i64;
#define NI __attribute__((noinline))
void emit(unsigned v);
void test(void);
static NI void emit64(u64 v) { emit((u32)v); emit((u32)(v >> 32)); }
static NI void emitf(float f) { union { float f; u32 u; } x; x.f = f; emit(x.u); }
static NI void emitd(double d) { union { double d; u32 u[2]; } x; x.d = d; emit(x.u[0]); emit(x.u[1]); }
/* an opaque value: the compiler cannot fold what goes through this (a volatile cell in the shim, so the scaffolding has no stack slot of its own) */
extern volatile u32 v_cell;   /* defined by the harness shim */
extern volatile u64 v64_cell;
static NI u32 V(u32 x) { v_cell = x; return v_cell; }
static NI u64 V64(u64 x) { v64_cell = x; return v64_cell; }
#endif
