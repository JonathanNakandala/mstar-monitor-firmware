#include "stock_up2718q.h"

/* Deliberately wrong (a planted mistake for gate.py), emulator only: one extra register write (0xa0000731). */
volatile uint32_t done_once;

void once(uint32_t id) {
    (void)id;
    if (done_once)
        return;
    done_once = 1;
    *(volatile uint8_t *)0xA0000731u = 0x5a;
}
