/* Pixel compensation for the zones (recipes/pixel_compensation) as an option of the block: the menu row instead of VCP
 * EB. Every LD set-up of stock turns it off again, and the row shows what the hardware holds. */
#include "fixes.h"

#include "../recipes/pixel_compensation/pixcomp.c"

uint32_t pixcomp_on(void) { return comp_is_on() != 0; }

void pixcomp_set(uint32_t on) {
    if (on)
        hooks_install(G_DDC); /* so that FE40 turns it off again */
    comp_set(on);
}
