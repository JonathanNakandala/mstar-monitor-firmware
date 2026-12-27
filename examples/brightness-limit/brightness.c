/* A brightness above 100 from the computer is ignored. Dell UP2718Q, emulator only. README.md says why. */
#include "stock_up2718q.h"

/* The message of the first input. The others follow, 0x40 bytes apart. */
#define MESSAGE 0x4878e2u

extern uint32_t orig_ddc_ci_command_dispatch(uint32_t input);

uint32_t check_brightness(uint32_t input) {
    const volatile uint8_t *m = (const volatile uint8_t *)(MESSAGE + input * 0x40);
    /* m[1]: 03 = set. m[2]: which setting, 10 = brightness.
     * m[3], m[4]: the value, high byte first. */
    if (m[1] == 0x03 && m[2] == 0x10 && (m[3] << 8 | m[4]) > 100)
        return 0; /* do nothing */
    return orig_ddc_ci_command_dispatch(input);
}
