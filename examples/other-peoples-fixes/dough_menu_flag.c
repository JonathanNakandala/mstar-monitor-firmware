/* Dough Spectrum One ES07D03, firmware Beta 03: forget the "input menu is open" mark once no menu is open. */
#include <stdint.h>

#define MENU_STATE (*(volatile uint8_t *)0x457854) /* 6: no menu */
#define INPUT_MENU (*(volatile uint8_t *)0x453c72) /* bit 0: the input menu is open */

void stock_step(void); /* the call that was here before */

void main_loop_step(void) {
    if (MENU_STATE == 6 && (INPUT_MENU & 1))
        INPUT_MENU &= 0xfe;
    stock_step();
}
