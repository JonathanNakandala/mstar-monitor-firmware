#include "stock_up2718q.h"

/* The position of the highest set bit; 0 for 0, as the stock function answers. */
uint32_t floor_log2_fast(uint32_t x) {
    uint32_t n = 0;
    for (uint32_t s = 16; s; s >>= 1) {
        if (x >> s) {
            x >>= s;
            n += s;
        }
    }
    return n;
}
