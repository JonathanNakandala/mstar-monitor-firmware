/* Samsung LC34G55T, firmware 1005.3: say which input is on the screen when a computer asks. */
#include <stdint.h>

#define SETTINGS  (*(volatile uint8_t *volatile *)0x3c41b0)
#define REPLY_MAX (*(volatile uint8_t *)0x4c1b1e)
#define REPLY_NOW (*(volatile uint8_t *)0x4c1b15)

void report_shown_input(void) {
    volatile uint8_t *settings = SETTINGS;
    uint8_t port = settings[0xe5 + settings[0xe4]]; /* the input of the main window */

    REPLY_MAX = 0x0e;
    REPLY_NOW = port == 0 ? 0x09 : port == 1 ? 0x06 : 0x0a; /* DisplayPort, HDMI, anything else */
}
