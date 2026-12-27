/* Developer mode on the monitor: the gates, arming from the physical button, the DDC/CI messages and the hook points.
 *
 * Armed only by holding SELECT for 3 s on the arming row of Custom > Developer mode, with "Custom features" on and not
 * in safe mode. SELECT is bit 0x10 of the button byte the standby processor publishes at its XDATA 0x5f80: the stock
 * key code 0x24, which every menu key table uses to choose a row. (0x02 is Exit, 0x01 power, 0x20, 0x04 and 0x08 the
 * shortcut buttons.)
 *
 * Disarms: holding SELECT again, power off or standby (and the block is read from flash again at the next start), 30
 * minutes without a message, 8 hours, the third fault, master off, Back to stock, FE40, Set VCP D6 other than 1.
 * Nothing is saved. */
#include "menu.h"
#include "dev.h"

#define TICK_EVERY 10u
#define VALUE_EVERY 500u
#define TITLE_WINDOW 39u /* menu.c paints the title there */
#define CURVE_STEP 16u
#define CURVE_GAINS 33u /* LUT entries 0, 16, ... 496 and 511, the last value: entry 512 is the step after it */
#define LUT_VALUES 512u
#define GAIN_ONE 1000u

#define REAPPLY (*(volatile uint8_t *)0x004735e4u) /* stock: the next HDR pass rebuilds the table */
#define BYTE(at) (*(volatile const uint8_t *)(at))
#define HALF(at) (*(volatile const uint16_t *)(at))

void block_build_lut(uint32_t *lut);

struct dl dev;
uint32_t dev_curve_applied; /* the commit number of the curve program in the picture; 0: none */
static uint32_t ticked, valued, shown_as, shown_state;

#define DEV_AFTER_COMMAND()                                          \
    do {                                                             \
        if (dev.state == DL_READY && dev.hook == DL_HOOK_CURVE)      \
            hooks_install(G_LUT);                                    \
    } while (0)
#include "arm.c"

uint32_t dl_host_tick(void) { return fw_get_tick(); }

/* The fixed list (guest.h PEEK_*): RAM that stock or this block already reads. No register, so no read can hang. */
uint32_t dl_host_peek(uint32_t index, uint32_t *value) {
    const uint32_t port = BYTE(0x004ed994u) & 3u, source = 0x003bef14u + 0x60u * port;
    switch (index) {
    case 0: *value = fw_get_tick(); break;
    case 1: *value = hdr_active(); break;
    case 2: *value = BYTE(0x004736cbu); break;
    case 3: *value = HALF(0x004736deu); break;
    case 4: *value = HALF(0x004736e2u); break;
    case 5: *value = hdr_mode(); break;
    case 6: *value = BYTE(0x0046bb8eu); break;
    case 7: *value = port; break;
    case 8: *value = BYTE(0x004ed9bcu); break;
    case 9: *value = BYTE(0x004ed9c0u); break;
    case 10: *value = HALF(source + 0x1e); break;
    case 11: *value = HALF(source + 0x20); break;
    case 12: *value = BYTE(0x00487c90u + 0x7cu + 0xdu); break;
    default: return 0;
    }
    return 1;
}

/* A picture hook acts only while the screen that says "DEVELOPER MODE" is up. */
static uint32_t curve_wanted(void) {
    return gate() && dev.state == DL_READY && dev.hook == DL_HOOK_CURVE && screen_up() ? dev.commits : 0;
}

void dev_tick(void) {
    const uint32_t now = fw_get_tick();
    if (!gate() && dev.state != DL_DISARMED)
        dl_disarm(&dev);
    dl_idle_tick(&dev, now);
    arm_step(now);
    if (dev.state == DL_READY && dev.hook == DL_HOOK_TICK && now - ticked >= TICK_EVERY) {
        ticked = now;
        dl_hook_run(&dev, DL_HOOK_TICK, now, dev.runs, 0);
    }
    if (dev.state == DL_READY && dev.hook == DL_HOOK_ROW_VALUE && now - valued >= VALUE_EVERY) {
        valued = now;
        const uint32_t value = dl_hook_run(&dev, DL_HOOK_ROW_VALUE, now, dev.value, dev.value);
        if (dev.state == DL_READY)
            dev.value = value;
    }
    const uint32_t wanted = curve_wanted();
    if (wanted != dev_curve_applied) { /* stock builds its table again on its next HDR pass */
        dev_curve_applied = wanted;
        REAPPLY = 1;
    }
    if (dev_curve_applied)
        fw_osd_timer_reload(); /* stays up to be looked at; Back leaves and takes the curve off */
    const uint32_t summary = 1u + dev.state + (dev.hook << 2) + (dev.last_run << 4) + (dev.faults << 7) +
                             (dev.received << 9) + (dev.value << 21) + (dev.log_count << 25) +
                             (dev_curve_applied ? 1u << 31 : 0);
    if (summary != shown_as && page_active() && page_shown(ROW(0))) {
        shown_as = summary;
        page_redraw();
        if ((dev.state == DL_DISARMED) != (shown_state == DL_DISARMED))
            stock_zui_invalidate_window(TITLE_WINDOW); /* "DEVELOPER MODE" comes and goes */
        shown_state = dev.state;
    }
}

/* The "curve" hook: the program gives a gain in thousandths for each of 33 table entries, (index, stock entry) in. A
 * gain above 1000 counts as 1000, so no entry is ever above what would be there without it, and the table stays rising.
 * One fault and the whole table is left as it was. */
static void curve_apply(uint32_t *lut) {
    uint32_t gain[CURVE_GAINS];
    for (uint32_t i = 0; i < CURVE_GAINS; i++) {
        const uint32_t at = i * CURVE_STEP < LUT_VALUES ? i * CURVE_STEP : LUT_VALUES - 1u;
        const uint32_t g = dl_hook_run(&dev, DL_HOOK_CURVE, i, lut[at], GAIN_ONE);
        if (dev.state != DL_READY)
            return;
        gain[i] = g > GAIN_ONE ? GAIN_ONE : g;
    }
    uint32_t last = 0;
    for (uint32_t n = 0; n < LUT_VALUES; n++) {
        const uint32_t i = n / CURVE_STEP, part = n % CURVE_STEP;
        const uint32_t g = (gain[i] * (CURVE_STEP - part) + gain[i + 1u] * part) / CURVE_STEP;
        const uint32_t v = lut[n] - lut[n] / GAIN_ONE * (GAIN_ONE - g);
        last = lut[n] = v < last ? last : v;
    }
    lut[512] = lut[511] - lut[510];
}

void dev_build_lut(uint32_t *lut) {
    block_build_lut(lut);
    if (curve_wanted())
        curve_apply(lut);
}
