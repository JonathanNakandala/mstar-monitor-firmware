/* "Uniformity Compensation in HDR" (recipes/uniformity_in_hdr) as an option of the block: the menu row instead
 * of VCP E6. The recipe's own word is the gate of its code; it takes effect at the next HDR entry. */
#include "fixes.h"

#include "../recipes/uniformity_in_hdr/uniformity.c"

uint32_t uniformity_on(void) { return OPTION == OPTION_ON; }

void uniformity_set(uint32_t on) {
    if (on)
        hooks_install(G_UNIFORMITY | G_DDC); /* G_DDC: so that FE40 turns it off again */
    OPTION = on ? OPTION_ON : 0u;
}
