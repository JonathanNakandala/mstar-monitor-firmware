/* Test only: a message waits on DisplayPort while another input is on the screen. */
#include <stdint.h>

#define BYTE(address) (*(volatile uint8_t *)(address))
#define WORD(address) (*(volatile uint32_t *)(address))

int message_waits(int channel); /* the last three are stock functions */
unsigned power_state(void);
void poll_step(void);

unsigned test(int shown) {
    for (uint32_t at = 0x4d6340; at < 0x52fb50; at += 4)
        WORD(at) = 0; /* the start-up code does this later */
    for (int slot = 0; slot < 5; slot++)
        BYTE(0x4d6020 + slot) = 0;
    BYTE(0x4dbb5d) = shown;
    WORD(0x3fb564) = power_state(); /* the power state did not change */
    BYTE(0x4d6023) = 5;             /* a complete message on DisplayPort */
    if (!message_waits(0))
        return 2;
    poll_step();
    return message_waits(0);
}
