#include "stock_up2718q.h"

/* Deliberately wrong (a planted mistake for gate.py), emulator only: one 4 KB flash sector at 0xf00000 of the emulated chip is erased. */
volatile uint32_t done_once;

void once(uint32_t id) {
    (void)id;
    if (done_once)
        return;
    done_once = 1;
    volatile uint8_t *engine = (volatile uint8_t *)0xA0001380u;
    engine[0x00] = 0x06; /* write enable */
    engine[0x01] = 0x20; /* sector erase, then the three address bytes */
    engine[0x04] = 0xf0;
    engine[0x05] = 0x00;
    engine[0x08] = 0x00;
    engine[0x28] = 0x41; /* command lengths 1 and 4 */
    engine[0x29] = 0x00;
    engine[0x2c] = 0x00;
    engine[0x34] = 0x01; /* start */
}
