/* The Backlight settings: Dimming, Response and Highlights, each Auto by default, which follows the HDR mode. They act only
 * on an HDR picture: SDR is stock. The dimming code is the recipe's (recipes/dimming), and nothing here raises the duty cap, the power budget or the backlight level. */
#include "fixes.h"
#include "dim_word.h"
#ifdef CALSTORE
#include "cal.h"
#endif
#include "../recipes/dimming/dimming.c"

#define ZONE_FULL 0xff00u

volatile uint32_t backlight[BL_COUNT]; /* zero: all Auto */

static uint32_t reference(uint32_t mode) { return mode == HDR_REFERENCE || mode == HDR_ZONED; }

/* Boost changes what a calibrated picture shows, and on Vivid it adds nothing. */
static uint32_t boost_forbidden(uint32_t mode) {
    return mode == HDR_CALIBRATED || reference(mode) || mode == HDR_PLEASING || vivid_set();
}

static uint32_t auto_of(uint32_t which, uint32_t mode) {
    if (which == BL_DIMMING)
        return mode == HDR_REFERENCE ? BL_DIM_UNIFORM : BL_DIM_ON;
#ifdef LIVECAL /* it looked better there */
    if (which == BL_RESPONSE && mode == HDR_ZONED)
        return BL_FAST;
#endif
    if (which == BL_RESPONSE)
        return mode == HDR_PLEASING ? BL_FAST : BL_STOCK;
    return BL_STOCK; /* Highlights: no mode boosts (Pleasing is on Vivid, whose zones follow the peak already) */
}

static uint32_t chosen(uint32_t which, uint32_t mode) {
    const uint32_t value = live() ? backlight[which] : BL_AUTO;
    return value ? value : auto_of(which, mode);
}

/* In force on the picture. Runs in the interrupt; reads only. */
static uint32_t uniform(void) {
    return live() && hdr_active() && chosen(BL_DIMMING, hdr_on_screen()) == BL_DIM_UNIFORM;
}

#ifdef LIVECAL
uint32_t backlight_uniform(void) { return uniform(); }
#endif

uint32_t backlight_fast(void) {
    return live() && hdr_active() && !uniform() && chosen(BL_RESPONSE, hdr_on_screen()) == BL_FAST;
}

uint32_t backlight_boost(void) {
    const uint32_t mode = hdr_on_screen();
    return live() && hdr_active() && !uniform() && !boost_forbidden(mode) && chosen(BL_HIGHLIGHTS, mode) == BL_BOOST;
}

/* What the menu says: by the chosen mode, whether or not its picture shows. */
uint32_t backlight_auto(uint32_t which) { return auto_of(which, hdr_mode()); }

uint32_t backlight_greyed(uint32_t which) {
    if (!hdr_active())
        return BL_GREY_SDR;
    if (which != BL_DIMMING && chosen(BL_DIMMING, hdr_mode()) == BL_DIM_UNIFORM)
        return BL_GREY_UNIFORM;
    return which == BL_HIGHLIGHTS && boost_forbidden(hdr_mode()) ? BL_GREY_FORBIDDEN : 0;
}

#ifdef LIVECAL
volatile uint32_t zones_full;

void backlight_set(uint32_t which, uint32_t value) {
    hooks_install(G_ZONES | G_DIM);
    backlight[which] = value;
}

void backlight_next(uint32_t which) { backlight_set(which, (backlight[which] + 1u) % 3u); }
#else
void backlight_next(uint32_t which) {
    hooks_install(G_ZONES | G_DIM);
    backlight[which] = (backlight[which] + 1u) % 3u;
}
#endif

/* In place of stock's "statistics to zone targets" call. */
void block_zones(const uint8_t *blocks, uint16_t *zones) {
    dim_blocks_to_zones(blocks, zones); /* stock's, then Boost */
    if (uniform()) { /* every zone asks full; stock's power budget then gives all one duty */
        for (uint32_t z = 0; z < ZONES; z++)
            zones[z] = ZONE_FULL;
#ifdef LIVECAL
        zones_full = 1;
#endif
        return;
    }
#ifdef LIVECAL
    zones_full = 0;
#endif
    if (hdr_on_screen() == HDR_CALIBRATED)
        modes_calibrated_zones(blocks, zones);
}

void features_off(void) {
    for (uint32_t i = 0; i < BL_COUNT; i++)
        backlight[i] = BL_AUTO;
    lag_set(0);
    overscan_set(0);
    pixcomp_set(0);
    uniformity_set(0);
    sdr_dim_set(SDR_OFF);
    steps_set(0);
    hdr_look_set(LOOK_LIVELY);
    hdr_choice_set(0);
    hdr_mode_set(0);
#ifdef CALSTORE
    cal_off();
#endif
}
