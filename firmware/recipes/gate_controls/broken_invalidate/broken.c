#include "stock_up2718q.h"

/* Deliberately wrong (a planted mistake for gate.py): every fifth invalidation is lost. */
uint32_t orig_zui_invalidate_window(uint32_t id);

volatile uint32_t drop_count;

uint32_t drop_some(uint32_t id) {
    if (++drop_count % 5 == 0)
        return 0;
    return orig_zui_invalidate_window(id);
}
