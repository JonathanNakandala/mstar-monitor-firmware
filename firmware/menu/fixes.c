/* The fixes that can act after the block has loaded, hooked at run time: DDC input (recipes/ddc_checks), Factory Reset
 * keeping CAL1 and CAL2, and, as assembly in menu_sites.py, the standby race and the FreeSync limit. Each passes
 * through to stock while its byte is 0 or the manager has stopped calling (FE40). Not here: the settings clamp and the
 * boot logo guard, which act before any module runs. */
#include "fixes.h"

#include "../recipes/ddc_checks/ddc_checks.c"
#include "../recipes/hdr_rgb_range/range.c"

#define SETTINGS_BYTES (*(volatile const uint8_t *volatile *)0x003bfd70u)
#define FACTORY_FLAGS 0x0c3bu /* bit 1: factory mode */

#ifdef BACKLIGHT_RECIPES
/* sdr_dimming.c and led_steps.c: the choice, and what the last frame was sent with. */
#define SDR_WORD (*(volatile uint32_t *)0x00533560u)
#define SDR_APPLIED (*(volatile uint32_t *)0x00533568u)
#define SDR_WORD_ACCURATE 0x53444d41u
#define SDR_WORD_DEEP 0x53444d44u
#define STEPS_WORD (*(volatile uint32_t *)0x00533564u)
#define STEPS_APPLIED (*(volatile uint32_t *)0x0053356cu)
#define STEPS_WORD_ON 0x46494e31u
#endif

extern void fw_cal_slots_erase_all(void);
extern void orig_fn_2b95e1(uint32_t window, uint32_t enable);

uint32_t fix_ddc_parse(uint32_t port) {
    return fix_on(FIX_DDC) ? ddc_checked_parse(port) : orig_ddc_ci_command_dispatch(port);
}

uint32_t fix_ddc_vendor(uint32_t type, uint32_t port) {
    return fix_on(FIX_DDC) ? ddc_checked_vendor(type, port) : orig_dell_cal_subcode_dispatch(type, port);
}

/* The HDR input conversion, then limited-range RGB expanded as SDR does it. No row: stock only once FE40 has stopped
 * the block's calls. */
void fix_hdr_range(uint32_t window, uint32_t enable) {
    orig_fn_2b95e1(window, enable);
    if (live())
        range_after(window, enable);
}

/* In place of the reset executor's one call of the CAL erase. Factory mode is the deliberate way to erase. */
void fix_cal_erase(void) {
    if (!fix_on(FIX_RESET) || (SETTINGS_BYTES[FACTORY_FLAGS] & 2u))
        fw_cal_slots_erase_all();
}

static const uint16_t fix_group[FIXES] = {G_FIX_DDC, G_FIX_RESET, G_FIX_STANDBY, G_FIX_FSLIMIT};
static uint32_t missing; /* groups not hooked */

void fixes_start(void) {
    missing = hooks_foreign(G_FIXES);
    for (uint32_t i = 0; i < FIXES; i++)
        FIX_BYTE[i] = 1;
    FIX_BYTE[OPT_OVERSCAN] = 0;
    uniformity_set(0); /* the word is in RAM that no start clears */
#ifdef BACKLIGHT_RECIPES
    SDR_WORD = SDR_APPLIED = STEPS_WORD = STEPS_APPLIED = 0;
#endif
    hooks_install(G_FIXES & ~missing);
}

uint32_t fix_missing(uint32_t which) { return (missing & fix_group[which]) != 0; }

void fix_toggle(uint32_t which) {
    which &= FIXES - 1u; /* bounds the store for the lint as well */
    if (!fix_missing(which))
        FIX_BYTE[which] = !FIX_BYTE[which];
}

uint32_t overscan_off(void) { return FIX_BYTE[OPT_OVERSCAN]; }

/* Takes effect when stock next sets the window up (signal or layout change). */
void overscan_set(uint32_t off) {
    FIX_BYTE[OPT_OVERSCAN] = (uint8_t)off;
    if (off)
        hooks_install(G_OVERSCAN);
}

#ifdef BACKLIGHT_RECIPES
uint32_t sdr_dim_choice(void) {
    const uint32_t word = SDR_WORD;
    return word == SDR_WORD_ACCURATE ? SDR_ACCURATE : word == SDR_WORD_DEEP ? SDR_DEEP : SDR_OFF;
}

/* The recipe's hooks stay once written: with the word 0 they send one stock frame and then do nothing. */
void sdr_dim_set(uint32_t choice) {
    if (choice)
        hooks_install(G_SDR_DIM | G_DDC); /* DDC: so that FE40 turns it off again */
    SDR_WORD = choice == SDR_ACCURATE ? SDR_WORD_ACCURATE : choice == SDR_DEEP ? SDR_WORD_DEEP : 0;
}

uint32_t steps_on(void) { return STEPS_WORD == STEPS_WORD_ON; }

void steps_set(uint32_t on) {
    if (on)
        hooks_install(G_STEPS | G_DDC);
    STEPS_WORD = on ? STEPS_WORD_ON : 0;
}
#endif
