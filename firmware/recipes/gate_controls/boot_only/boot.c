#include "stock_up2718q.h"

uint32_t orig_window_records_init(uint32_t a, uint32_t b, uint32_t c);

uint32_t pass_through(uint32_t a, uint32_t b, uint32_t c) {
    return orig_window_records_init(a, b, c);
}
