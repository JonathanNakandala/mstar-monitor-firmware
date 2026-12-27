/* The test patterns and the self-test: white full screen, white window, colour cycle and stock's self-test, without the
 * factory flag. Everything here is registers and RAM; nothing is written to EEPROM or flash, and the factory flag (settings
 * 0xc3b) is neither read nor set. */
#include "menu.h"

static uint32_t shown_before[(NEW_COUNT + 32u) >> 5]; /* the windows that were on screen */

#define LIMIT_TICKS 60000u /* a pattern ends by itself after a minute (tick: 1 ms) */
#define STEP_TICKS 2000u   /* colour cycle: per colour */
#define SHOWN_WORDS ((NEW_COUNT + 32u) >> 5)

uint32_t page_mode;
static uint32_t started, colour, running_row;

/* The stock burn-in order: red, green, blue, cyan, magenta, yellow, white, black (generator indices 0..5, 7, 6). */
#define CYCLE_COLOUR(i) ((i) < 6u ? (i) : 13u - (i))

/* What the pattern functions write: colour, rectangle, a mode byte and the two enable bytes (whose "off" clears a bit
 * that was set before). */
static const uint32_t pattern_regs[] = {0x0f902f2f, 0x0f902b2f, 0x0f902f0e, 0x0f902f0f, 0x0f902f10, 0x0f902f11,
                                        0x0f902f12, 0x0f902f13, 0x0f902f14, 0x0f902f15, 0x10902f48, 0x20902f20, 0x20902b20};
#define REGS (sizeof pattern_regs / sizeof *pattern_regs)
static uint8_t regs_before[REGS];

static void save_registers(void) {
    for (uint32_t i = 0; i < REGS; i++)
        regs_before[i] = (uint8_t)fw_scaler_read(pattern_regs[i]);
}

/* The menu is taken off the screen for the pattern; which windows were shown is kept and put back. */
static void hide_menu(void) {
    for (uint32_t i = 0; i < SHOWN_WORDS; i++)
        shown_before[i] = stock_shown_window_bits[i];
    stock_window_show(0, 0);
    stock_window_show(ENTRY_ROW, 0); /* outside the root's id range */
    stock_window_show(LIST, 0);
    stock_focus_window = (uint16_t)running_row; /* hiding it dropped the focus; keys must still reach this row */
}

static void restore_menu(void) {
    for (uint32_t i = 0; i < SHOWN_WORDS; i++)
        stock_shown_window_bits[i] = shown_before[i];
    stock_zui_invalidate_window(0);
    page_redraw();
}

void page_start(uint32_t row) {
    if (row == AT_SELFTEST) {
        page_mode = MODE_SELFTEST; /* entered from page_tick, outside the menu's event handling */
        return;
    }
    running_row = ROW(row);
    started = fw_get_tick();
    hide_menu();
    save_registers();
    if (row == AT_WINDOW) {
        page_mode = MODE_WINDOW;
        fw_pattern_window(1, 50, 50);
        return;
    }
    page_mode = row == AT_WHITE ? MODE_WHITE : MODE_CYCLE;
    fw_pattern_full(1);
    if (row == AT_CYCLE) {
        colour = 0;
        fw_pattern_colour(CYCLE_COLOUR(0u));
    }
}

static void pattern_off(void) {
    if (page_mode == MODE_WINDOW)
        fw_pattern_window(0, 0, 0);
    else if (page_mode != MODE_NONE)
        fw_pattern_full(0);
    for (uint32_t i = 0; i < REGS; i++)
        fw_scaler_write(pattern_regs[i], regs_before[i]);
    page_mode = MODE_NONE;
}

void page_stop(void) {
    if (page_mode == MODE_NONE)
        return;
    pattern_off();
    page_keys_idle();
    restore_menu();
}

/* The stock self-test, entered as the 5 s button hold enters it (OsdTimeoutHandler, pending flag 0x8000), except that
 * the counter at setting 0xc07 is not raised and nothing is saved. */
static void self_test(void) {
    volatile uint8_t *const ui = (volatile uint8_t *)0x46e088;
    volatile uint32_t *const pending = (volatile uint32_t *)0x46a45c;
    volatile uint16_t *const mode_bits = (volatile uint16_t *)0x46bb54;
    volatile uint8_t *const record = (volatile uint8_t *)(0x3bef14u + 0x60u * *(volatile uint8_t *)0x487d29 + 0x18);
    *record |= 2;
    ui[0] = 0x16;
    ui[1] = 0;
    ui[3] = 0; /* step counter */
    *pending = (*pending | 0x4000u) & ~0x8000u;
    *mode_bits &= (uint16_t)~0x100u;
    fw_ui_event(0x18); /* draws the test's first screen */
}

/* Every main loop pass. */
void page_tick(void) {
    if (page_mode == MODE_NONE)
        return;
    if (page_mode == MODE_SELFTEST) {
        page_mode = MODE_NONE;
        self_test();
        return;
    }
    if (!page_active() || stock_focus_window != running_row) {
        pattern_off(); /* something else closed or moved the menu: it draws itself */
        return;
    }
    const uint32_t age = fw_get_tick() - started;
    if (age >= LIMIT_TICKS) {
        page_stop();
        return;
    }
    fw_osd_timer_reload(); /* our limit, not the menu time-out, ends the pattern */
    if (page_mode == MODE_CYCLE && colour != (age / STEP_TICKS) % 8u) {
        colour = (age / STEP_TICKS) % 8u;
        fw_pattern_colour(CYCLE_COLOUR(colour));
    }
}
