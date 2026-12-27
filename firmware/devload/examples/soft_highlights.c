/* Hook "curve": a gain in thousandths for each of 33 entries of the monitor's HDR table. `stock` is the entry, linear light
 * with 0xfff00000 as the table's full scale. Here: untouched up to KNEE, then down to (1000 - DEPTH) thousandths.
 * The monitor limits any gain to 1000, applies it only in HDR and only while the Developer screen is up. */
#include "guest.h"

#define KNEE 10u   /* thousandths of full scale */
#define SPAN 20u   /* how far above the knee the gain reaches its lowest */
#define DEPTH 250u

PATCH(uint32_t index, uint32_t stock) {
    const uint32_t level = stock / (0xfff00000u / 1000u);
    uint32_t over = level > KNEE ? level - KNEE : 0u;
    if (over > SPAN)
        over = SPAN;
    const uint32_t gain = 1000u - over * DEPTH / SPAN;
    if (index == 32u)
        host_log(gain);
    return gain;
}
