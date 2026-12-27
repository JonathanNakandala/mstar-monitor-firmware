/* A local array of five 64-bit constants is a 40 byte copy from the constant pool. This once crashed the compiler at -O0 and -O1. */
typedef unsigned long long u64;
void use(u64);
void f(unsigned i) { u64 vals[] = { 1, 2, 3, 4, 5 }; use(vals[i]); }
