#include "stock_up2718q.h"

/* Deliberately wrong (a planted mistake for gate.py), emulator only: one byte is written to the EEPROM. */
volatile uint32_t done_once;

void once(uint32_t id) {
    (void)id;
    if (done_once)
        return;
    done_once = 1;
    ((void (*)(uint32_t, uint32_t))stock_eeprom_write_u8)(0x1f000u, 0x5au);
}
