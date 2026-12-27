#include "cube.h"

/* Picture registers the live build may set besides the calibration data. Included by menu/hdr.c before apply.c.
 *
 *  1. In the two Reference modes, whether armed or not: six-colour saturation and hue as HDR has them after a power-on.
 *     Stock's presets Movie, Game and Custom Color leave their saturation for green, magenta and yellow and all six hues
 *     behind, and neither HDR nor Standard clears them. What was there is put back when the mode is left.
 *  2. Test switches, off by default: stages of stock's HDR path that SDR does not have. Two ways set them. The calibration
 *     data says which belong to each mode: they are set again after every load of stock's HDR tables, as its matrix and
 *     curve are. A message while armed sets others, or none, by hand: they replace the data's until stock's next load.
 *
 * Every value is one stock writes itself (the emulator test custom_menu_live_stages.rs compares them with stock's own). A register is
 * written only if it differs, what it held is kept, and it is put back only while it still holds our value: if stock has
 * set it since, stock's value stands. None of these registers is part of local dimming or of the LED drive.
 *
 * Stock's setters work on every pipe of the window, with other registers for an even pipe than for an odd one. Seen in the
 * emulator is a window on pipe 1 alone, and only that case is handled: with any other, nothing is written and the switches
 * are refused. */
extern uint32_t fw_riu_read(uint32_t address);
extern void fw_riu_write_masked(uint32_t address, uint32_t value, uint32_t mask); /* takes stock's register lock */

#ifndef PIPE_BASE /* the host tests have no such tables */
#define WINDOW_PIPES(w) (*(const volatile uint16_t *)(uintptr_t)(0x4ed96cu + (w) * 0xa0u + 0x2au)) /* one bit each */
#define PIPE_1_BASE (*(const volatile uint32_t *)(uintptr_t)(0x487c90u + 0x7cu + 4u))
#define PIPE_BASE() (SETTINGS[0xc57] < 2u && WINDOW_PIPES(SETTINGS[0xc57]) == 2u ? PIPE_1_BASE : 0)
#endif

struct reg {
    uint32_t address; /* without the pipe's base */
    uint8_t mask, ours, was, seen, held; /* seen: how our value reads, in case a bit does not read back */
};
#define XC(bank, offset) (((uint32_t)(bank) << 24) | 0x00800000u | (offset))
#define R(bank, offset, mask, value) {XC(bank, offset), mask, value, 0, 0, 0}

static struct reg neutral[] = {
    R(0x2b, 0xc4, 0xff, 0), R(0x2b, 0xc7, 0xff, 0), R(0x2b, 0xc8, 0xff, 0), /* saturation: green, magenta, yellow */
    R(0x2b, 0xd2, 0x64, 0),                                                 /* ... their fifth bits */
    R(0x1c, 0x4b, 0x7f, 0), R(0x1c, 0x4c, 0x7f, 0), R(0x1c, 0x4d, 0x7f, 0), /* hue: red to yellow; 0 is slider 50 */
    R(0x1c, 0x4e, 0x7f, 0), R(0x1c, 0x4f, 0x7f, 0), R(0x1c, 0x50, 0x7f, 0),
};
static struct reg six[] = {R(0x2b, 0xc0, 0x40, 0)}; /* the six-colour block, as color_saturation_enable(window, 0) */
static struct reg curve[] = {R(0x1a, 0x08, 0x80, 0)}; /* the brightness curve, as stock's 0x209565(window, 0) when HDR ends */
static struct reg back[18];                         /* YCbCr to RGB, nine words */
#define COUNT(a) (sizeof(a) / sizeof(a)[0])
uint32_t live_stages, live_strength = 50u, live_stages_manual;
static uint32_t due; /* stock has loaded its tables: the data's switches follow, once the load is over */

static void hold(struct reg *r, uint32_t n, uint32_t on) {
    const uint32_t base = PIPE_BASE();
    for (; n--; r++) {
        if (!base) {
            r->held = 0;
            continue;
        }
        if (!on && !r->held)
            continue;
        const uint32_t now = fw_riu_read(base + r->address) & r->mask;
        if (on && now != r->ours) {
            if (!r->held || now != r->seen)
                r->was = (uint8_t)now;
            fw_riu_write_masked(base + r->address, r->ours, r->mask);
            r->seen = (uint8_t)(fw_riu_read(base + r->address) & r->mask);
            r->held = r->held || r->seen != now;
        } else if (!on && r->held) {
            if (now == r->seen)
                fw_riu_write_masked(base + r->address, r->was, r->mask);
            r->held = 0;
        }
    }
}

static void forget_held(struct reg *r, uint32_t n) {
    while (n--)
        r[n].held = 0;
}

static uint32_t any_held(const struct reg *r, uint32_t n) {
    uint32_t held = 0;
    while (n--)
        held |= r[n].held;
    return held;
}

/* What stock's ace_set_saturation(window, v) writes in HDR (0x2b41d9): the full-range BT.601 table, in 1/1024, that undoes
 * the full-range conversion before it, with its colour terms times v / 128. v comes from the slider as stock's menu makes it
 * (0x26402a): 128 for 50, no change. Stock's HDR load leaves the limited-range table here instead: 1639 1196 0 / -835 1196
 * -402 / 0 1196 2072. */
static void back_set(uint32_t strength) {
    static const int16_t matched[9] = {1436, 1024, 0, -731, 1024, -352, 0, 1024, 1815};
    const int32_t scale = (int32_t)((strength * 128u + 25u) / 50u);
    for (uint32_t i = 0; i < 9; i++) {
        const int32_t v = i % 3u == 1u ? matched[i] : (matched[i] * scale) >> 7;
        for (uint32_t k = 0; k < 2; k++) {
            struct reg *const r = &back[2u * i + k];
            r->address = XC(0x10, 0x4cu + 2u * i + k);
            r->mask = 0xff;
            r->ours = (uint8_t)(v >> (8u * k));
        }
    }
}

/* When HDR ends, stock writes all three itself (block and curve off, conversion the identity), so what was kept is of no
 * more use. */
static void switches_off(void) {
    if (!hdr_active()) {
        forget_held(back, COUNT(back));
        forget_held(six, COUNT(six));
        forget_held(curve, COUNT(curve));
    }
    hold(back, COUNT(back), 0);
    hold(curve, COUNT(curve), 0);
    hold(six, COUNT(six), 0);
}

/* Sets the switches; 0: refused. Changing them goes through all off, so that what is kept is always stock's. */
static uint32_t set_switches(uint32_t stages, uint32_t strength) {
    if (stages > LS_ALL || (stages && !(hdr_on_screen() && PIPE_BASE())) ||
        ((stages & LS_STRENGTH) && (strength < LS_LEAST || strength > LS_MOST)))
        return 0;
    if (live_stages)
        switches_off();
    live_stages = stages;
    live_strength = stages & LS_STRENGTH ? strength : 50u;
    if (stages & LS_SIX_OFF)
        hold(six, COUNT(six), 1);
    if (stages & LS_CURVE_OFF)
        hold(curve, COUNT(curve), 1);
    if (stages & (LS_MATCHED | LS_STRENGTH)) {
        back_set(live_strength);
        hold(back, COUNT(back), 1);
    }
    return 1;
}

uint32_t live_stages_set(uint32_t stages, uint32_t strength) {
    if (!set_switches(stages, strength))
        return 0;
    live_stages_manual = 1;
    due = 0;
    return 1;
}

void live_stages_clear(void) {
    set_switches(0, 0);
    live_stages_manual = due = 0;
}

void live_stages_release(void) {
    if (live_stages_manual) {
        live_stages_clear();
        due = 1;
    }
}

static uint32_t reference_shown(void) {
    const uint32_t mode = hdr_on_screen();
    return mode == HDR_REFERENCE || mode == HDR_ZONED;
}

/* A changed Smart HDR setting: stock has set the six saturations and hues to 0 itself, but not their fifth bits. */
static void neutral_end(void) {
    if (!normal_set()) {
        forget_held(neutral, 3);
        forget_held(neutral + 4, COUNT(neutral) - 4u);
    }
    hold(neutral, COUNT(neutral), 0);
}

/* From inside each load of stock's HDR tables. By then stock has written the six-colour block again, and it writes the
 * return conversion right after: nothing to put back there. The curve's enable it writes only when HDR starts. */
static void stages_loaded(void) {
    forget_held(six, COUNT(six));
    hold(curve, COUNT(curve), 0);
    forget_held(back, COUNT(back));
    live_stages = 0;
    live_strength = 50u;
    live_stages_manual = 0;
    due = 1; /* not here: stock writes the return conversion after this */
    if (reference_shown())
        hold(neutral, COUNT(neutral), 1);
    else
        neutral_end();
}

/* Every main loop pass: a mode or an HDR picture that ended without another load. */
void live_stages_tick(void) {
    if (live_stages && !hdr_on_screen())
        live_stages_clear();
    if (due) {
        const struct lc_switches wanted = store_switches(hdr_on_screen());
        due = 0;
        if (wanted.on)
            set_switches(wanted.on, wanted.strength);
    }
    if (any_held(neutral, COUNT(neutral)) && !reference_shown())
        neutral_end();
}

/* Before another mode is chosen, before the manager stops calling us, and when stock says that HDR ends. */
void live_stages_leave(void) {
    live_stages_clear();
    hold(neutral, COUNT(neutral), 0);
}

/* For the status: LS_* as set, LS_NEUTRAL if saturation and hue are in the defined state now, LS_REPLACED if another
 * preset's values had to be replaced for it. */
uint32_t live_stages_status(void) {
    const uint32_t base = PIPE_BASE();
    uint32_t wrong = !base;
    for (uint32_t i = 0; i < COUNT(neutral); i++)
        wrong |= (fw_riu_read(base + neutral[i].address) & neutral[i].mask) != neutral[i].ours;
    return live_stages | (wrong ? 0 : LS_NEUTRAL) | (any_held(neutral, COUNT(neutral)) ? LS_REPLACED : 0);
}

/* Which table downloads are on (0: on): stock reads and writes both bytes through the same accessor while it sets up HDR (the routines
 * 0x2bb64b for 7A:02 and 0x2c277c for 7A:04 of compiler/patchkit/functions.tsv). */
uint32_t live_download_bits(uint8_t *out) {
    static const uint32_t at[2] = {XC(0x7a, 0x02), XC(0x7a, 0x04)};
    const uint32_t base = PIPE_BASE();
    if (!base || !hdr_active())
        return 0;
    for (uint32_t i = 0; i < 2; i++)
        out[i] = (uint8_t)fw_riu_read(base + at[i]);
    return 1;
}
