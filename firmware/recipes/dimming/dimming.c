/* Dell UP2718Q local dimming: a Stock / Fast / Boost choice. Fast has been seen on the monitor, as part
 * of the custom menu; Boost ran in the emulator only.
 *
 * Nothing here writes a scaler register, a dimming setting or the LED driver. Four calls in the stock dimming path come
 * here; with the mode word unset (boot, or no menu module) every one of them does what stock does.
 *   Fast:  rise 192 and fall 240 instead of the registers' 246 and 246, and the filter is skipped, partly or wholly,
 *          when the zones on average are far from what is being shown (a scene cut).
 *   Boost: Fast, and a zone aims at min(block maximum, 2 x block average) when that is above the stock aim.
 * The power budget and the duty cap are applied later by stock code and are not touched. */
#include <stdint.h>

#define ZONES 384u
/* In the loader's reservation; written only by the menu module. Any other value means Stock. */
#ifndef MODE_WORD /* an including build (firmware/menu) keeps the word itself */
#define MODE_WORD (*(volatile uint32_t *)0x00533550u)
#endif
#define MODE_FAST 0x44494d01u
#define MODE_BOOST 0x44494d02u
#define PREVIOUS_OUTPUT ((uint16_t *)0x0047ec04u) /* the temporal filter's own copy of its last result */
#define FAST_RISE 192u                             /* stock registers: 246 */
#define FAST_FALL 240u                             /* stock registers: 246 */
#define CUT_LOW (24 << 8)                          /* mean distance per zone, 0..0xFF00 */
#define CUT_SHIFT 13                               /* full skip at CUT_LOW + (1 << CUT_SHIFT) = 56 << 8 */

/* Stock routines by run-time address (given to the linker by build_dimming.py, or by the menu's build). */
extern void fw_blocks_to_zones(const uint8_t *blocks, uint16_t *zones);
extern void fw_temporal_filter(uint16_t *target, uint16_t *out);
extern uint32_t fw_rise_register(void);
extern uint32_t fw_fall_register(void);

/* An including build may hold the two choices apart (firmware/menu: Response and Highlights). */
#ifdef DIM_FASTER
static uint32_t faster(void) { return DIM_FASTER(); }
#else
#define DIM_BOOSTING() (MODE_WORD == MODE_BOOST)
static uint32_t faster(void) {
    const uint32_t mode = MODE_WORD;
    return mode == MODE_FAST || mode == MODE_BOOST;
}
#endif

uint32_t dim_rise(void) { return faster() ? FAST_RISE : fw_rise_register(); }

uint32_t dim_fall(void) { return faster() ? FAST_FALL : fw_fall_register(); }

/* `blocks`: this build's statistics format, one block per zone of two bytes, average then maximum. */
void dim_blocks_to_zones(const uint8_t *blocks, uint16_t *zones) {
    fw_blocks_to_zones(blocks, zones);
    if (!DIM_BOOSTING())
        return;
    for (uint32_t z = 0; z < ZONES; z++) {
        const uint32_t twice = (uint32_t)blocks[2 * z] << 9, peak = (uint32_t)blocks[2 * z + 1] << 8;
        const uint32_t boosted = twice < peak ? twice : peak;
        if (boosted > zones[z])
            zones[z] = (uint16_t)boosted;
    }
}

/* Moving the filter's previous result part of the way to the target is the same as lowering its alpha by that part. */
void dim_temporal(uint16_t *target, uint16_t *out) {
    if (faster()) {
        uint16_t *const previous = PREVIOUS_OUTPUT;
        uint32_t sum = 0;
        for (uint32_t z = 0; z < ZONES; z++) {
            const int32_t d = (int32_t)target[z] - previous[z];
            sum += (uint32_t)(d < 0 ? -d : d);
        }
        int32_t over = (int32_t)(sum / ZONES) - CUT_LOW;
        if (over > 0) {
            if (over > 1 << CUT_SHIFT)
                over = 1 << CUT_SHIFT;
            for (uint32_t z = 0; z < ZONES; z++)
                previous[z] = (uint16_t)(previous[z] + ((((int32_t)target[z] - previous[z]) * over) >> CUT_SHIFT));
        }
    }
    fw_temporal_filter(target, out);
}

/* For a menu module, through the header at the start of this code (build_dimming.py). The custom menu does not use it.
 * `op`: 1 next choice, 2 back to Stock, 8 + row the text of a menu row. The row texts other than the choice itself are
 * the module's, kept here because it has no room for them. */
const char *dim_menu(uint32_t op) {
    static const char *const texts[] = {"", "Dim: Stock", "White screen", "White window",
                                        "Colour cycle", "Self-test", "Custom"};
    const uint32_t mode = MODE_WORD;
    if (op == 1)
        MODE_WORD = mode == MODE_FAST ? MODE_BOOST : mode == MODE_BOOST ? 0 : MODE_FAST;
    else if (op == 2)
        MODE_WORD = 0;
    if (op < 8 || op >= 8 + sizeof texts / sizeof *texts)
        return "";
    if (op == 9 && faster()) /* row 1: the choice */
        return mode == MODE_FAST ? "Dim: Fast" : "Dim: Boost";
    return texts[op - 8];
}
