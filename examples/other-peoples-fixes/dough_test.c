/* Test only: one step of the monitor's own code, with the numbers it leaves behind. */
#include <stdint.h>

#define BYTE(address) (*(volatile uint8_t *)(address))
#define WORD(address) (*(volatile uint32_t *)(address))
#define INPUT(n)      (0x3b4950 + 0xb0 * (n))

void set_limits(void); /* the last three are stock functions */
void no_signal(void);
void scan_step(int input, uint8_t *tried, uint16_t *timer, int period);

unsigned test(int what, int value) {
    uint16_t timer = 0;
    int input = BYTE(0x47faf5);

    BYTE(0x4551ae) &= 0xfe; /* normal use, not factory mode */
    BYTE(0x453c70) &= 0xf7; /* the start-up logo is over */
    BYTE(0x457854) = 6;     /* no menu */
    if (what == 0) {        /* passes until a signal is accepted, and until an input is given up */
        set_limits();
        return WORD(INPUT(value) + 0x18);
    }
    if (what == 1) { /* seconds from "No signal" to standby */
        no_signal();
        return BYTE(0x4551a6);
    }
    BYTE(0x45504c) = 1;              /* the input chip has said that it is ready */
    BYTE(0x453c72) = value >> 8 & 1; /* the "input menu is open" mark */
    BYTE(0x453bf2) = value;          /* inputs tried so far */
    BYTE(INPUT(input) + 0x20) |= 0x0c;
    scan_step(input, (uint8_t *)0x453bf2, &timer, 1);
    return 0;
}
