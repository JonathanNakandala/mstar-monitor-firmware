#include "m.h"
static NI u32 big_array(u32 n) { u32 a[1024], i, s = 0; for (i = 0; i < 1024; i++) a[i] = i * n + 1; for (i = 0; i < 1024; i += 3) s += a[i] ^ a[1023 - i]; return s; }
static NI u32 big_chars(u32 n) { char b[3000]; u32 i, s = 0; for (i = 0; i < 3000; i++) b[i] = (char)(i * n); for (i = 0; i < 3000; i += 7) s = s * 31 + (u8)b[i]; return s; }
static NI u32 pressure(u32 a, u32 b) {
  u32 v0 = a + 1, v1 = b + 2, v2 = a * 3, v3 = b * 5, v4 = a ^ b, v5 = a - b, v6 = a | b, v7 = a & b, v8 = a + b * 2, v9 = v0 * v1, v10 = v2 + v3, v11 = v4 - v5;
  u32 v12 = v6 ^ v7, v13 = v8 + v9, v14 = v10 * 3, v15 = v11 + 7, v16 = v12 >> 1, v17 = v13 << 1, v18 = v14 ^ v15, v19 = v16 + v17, v20 = v0 + v19, v21 = v1 ^ v18, v22 = v2 - v17, v23 = v3 + v16;
  u32 v24 = v4 * v5, v25 = v6 + v7, v26 = v8 - v9, v27 = v10 ^ v11, v28 = v12 + v13, v29 = v14 - v15, v30 = v18 * v19, v31 = v20 + v21;
  return v0 + v1 * 2 + v2 * 3 + v3 + v4 + v5 + v6 + v7 + v8 + v9 + v10 + v11 + v12 + v13 + v14 + v15 + v16 + v17 + v18 + v19 + v20 + v21 + v22 + v23 + v24 + v25 + v26 + v27 + v28 + v29 + v30 + v31;
}
static NI u32 chain(u32 n) { u32 pad[40], i; for (i = 0; i < 40; i++) pad[i] = n + i; return n == 0 ? pad[39] : chain(n - 1) + pad[n % 40]; }
void test(void) { emit(big_array(V(3))); emit(big_chars(V(5))); emit(pressure(V(0x1234), V(0x9ABC))); emit(pressure(V(0xFFFFFFFFu), V(2))); emit(chain(V(100))); }
