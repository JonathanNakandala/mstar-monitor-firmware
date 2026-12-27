/* What the rows say and do. One list of nine row windows serves every screen. "[exp]" marks a feature as experimental. */
#include "menu.h"
#include "fixes.h"
#ifdef CALSTORE
#include "cal.h"
#endif
#ifdef DEVLOAD
#include "dev.h"
#endif

uint32_t screen, master_on, start_flags;
static char tries = '?';

#ifdef LIVECAL
enum { S_TRIES, S_COPY, S_SAFE, S_ASIDE, S_ON, S_SAVED, S_HOURS, S_SIGNAL, S_OPTIONS, S_ROWS };
#elif defined(SIGNAL_IN_STATUS) /* "3D LUT >" or "Developer mode >" takes the Signal row's place */
enum { S_TRIES, S_COPY, S_SAFE, S_ASIDE, S_ON, S_SAVED, S_SIGNAL, S_OPTIONS, S_ROWS };
#else
enum { S_TRIES, S_COPY, S_SAFE, S_ASIDE, S_ON, S_SAVED, S_OPTIONS, S_ROWS };
#endif
#ifdef CALSTORE
#define FEATURES "9"
#elif defined(BACKLIGHT_RECIPES)
#define FEATURES "10"
#else
#define FEATURES "8"
#endif

#ifdef LIVECAL
/* The HDR modes in the order of the list. "Calibrated" is an earlier mode, kept in the plain build and not offered here. */
static const uint8_t modes_listed[] = {HDR_STOCK, HDR_REFERENCE, HDR_ZONED, HDR_PLEASING};
#define MODES_LISTED (sizeof modes_listed / sizeof *modes_listed)
static const char *const hdr[] = {"Stock", "Calibrated", "Reference", "Reference zoned", "Pleasing"};

static uint32_t mode_row(void) {
    uint32_t row = MODES_LISTED - 1u;
    while (row && modes_listed[row] != hdr_mode())
        row--;
    return row;
}

/* Stock's own count of the seconds it has been on, in its settings in RAM; stock alone counts and saves it. Four bytes,
 * since it lies at an odd address. Read in the main loop, where stock changes it. */
static uint32_t hours_used(void) {
    const volatile uint8_t *at = *(const volatile uint8_t *const volatile *)0x003bfd70u + 0xc01u;
    return ((uint32_t)at[0] | (uint32_t)at[1] << 8 | (uint32_t)at[2] << 16 | (uint32_t)at[3] << 24) / 3600u;
}
#endif

uint32_t screen_rows(void) {
#ifdef LIVECAL
    if (screen == SCREEN_MODES)
        return MODES_LISTED;
#endif
    if (screen == SCREEN_SIGNAL)
        return signal_rows();
#ifdef CALSTORE
    if (screen == SCREEN_CAL)
        return 5u;
#endif
#ifdef DEVLOAD
    if (screen == SCREEN_DEV)
        return DEV_ROWS;
#endif
    if (screen == SCREEN_HDR || screen == SCREEN_BACKLIGHT)
        return sub_rows();
    if (screen == SCREEN_OPTIONS)
        return OPTION_ROWS;
    return screen == SCREEN_HOME ? ROWS : screen == SCREEN_PATTERNS ? 4u : S_ROWS;
}

/* The loader's attempt record: byte 4 the attempts left, byte 5 its complement. */
void status_refresh(void) {
    uint8_t record[6];
    fw_eeprom_read(0x1ff00, record, sizeof record);
    const uint32_t valid = record[4] <= 3 && record[5] == (uint8_t)(0xffu - record[4]);
    tries = valid ? (char)('0' + record[4]) : '?';
}

char *put(char *out, const char *text) {
    while (*text)
        *out++ = *text++;
    *out = 0;
    return out;
}

char *put_number(char *out, uint32_t value) {
    char digits[10];
    uint32_t n = 0;
    do
        digits[n++] = (char)('0' + value % 10u);
    while (value /= 10u);
    while (n)
        *out++ = digits[--n];
    *out = 0;
    return out;
}

#include "screen_text.c"

#define TITLE_TEXT "Custom FW v" CUSTOM_VERSION

/* Row ROWS is the entry in Others; then the menu's title and the value of Others' Firmware row (menu.h). */
void row_text(uint32_t row, char *out) {
    static const char *const patterns[] = {"White screen", "White window", "Colour cycle", "Self-test"};
    if (row == ROWS)
        put(out, "Custom");
    else if (row == TEXT_OF_FIRMWARE) { /* stock's version, then ours: plain "M2T102" means the block is not running */
        for (uint32_t i = 0; i < sizeof fw_version_text; i++)
            *out++ = fw_version_text[i];
        put(out, " C" CUSTOM_VERSION);
    }
#ifdef DEVLOAD
    else if (row > ROWS)
        put(out, dev_title() ? dev_title() : start_flags & FLAG_SAFE ? TITLE_TEXT " safe" : TITLE_TEXT DEV_TITLE_TAG);
#endif
    else if (row > ROWS)
        put(out, start_flags & FLAG_SAFE ? TITLE_TEXT " safe" : TITLE_TEXT);
    else if (row >= screen_rows())
        put(out, "");
    else if (screen == SCREEN_HOME)
        home_text(row, out);
    else if (screen == SCREEN_PATTERNS)
        put(out, patterns[row & 3u]);
    else if (screen == SCREEN_SIGNAL)
        signal_text(row, out);
#ifdef CALSTORE
    else if (screen == SCREEN_CAL)
        cal_text(row, out);
#endif
#ifdef DEVLOAD
    else if (screen == SCREEN_DEV)
        dev_text(row, out);
#endif
    else if (screen == SCREEN_HDR || screen == SCREEN_BACKLIGHT)
        sub_text(row, out);
    else if (screen == SCREEN_OPTIONS)
        option_text(row, out);
#ifdef LIVECAL
    else if (screen == SCREEN_MODES)
        put(put(out, hdr[modes_listed[row]]), row == mode_row() ? " (on)" : "");
#endif
    else
        status_text(row, out);
}

uint32_t row_greyed(uint32_t row) {
#ifdef CALSTORE
    if (screen == SCREEN_CAL)
        return cal_row_greyed(row);
#endif
#ifdef DEVLOAD
    if (screen == SCREEN_DEV)
        return dev_greyed(row);
#endif
    if (screen == SCREEN_HDR || screen == SCREEN_BACKLIGHT)
        return sub_greyed(row);
    if (screen == SCREEN_OPTIONS)
        return option_greyed(row);
    return screen == SCREEN_HOME && !master_on && (row == H_HDR || row == H_LATENCY);
}

void row_select(uint32_t row) {
#ifdef LIVECAL
    if (screen == SCREEN_MODES) {
        if (row < MODES_LISTED && modes_listed[row] != hdr_mode())
            hdr_mode_set(modes_listed[row]);
        page_redraw();
        return;
    }
#endif
    if (screen == SCREEN_PATTERNS) {
        page_start(row);
        return;
    }
#ifdef CALSTORE
    if (screen == SCREEN_CAL) {
        cal_row_select(row);
        return;
    }
#endif
#ifdef SIGNAL_IN_STATUS
    if (screen == SCREEN_STATUS && row == S_SIGNAL) {
        signal_read();
        screen_show(SCREEN_SIGNAL, 0);
        return;
    }
#endif
#ifdef DEVLOAD
    if (screen == SCREEN_DEV) {
        dev_select(row);
        return;
    }
#endif
    if (screen == SCREEN_STATUS && row == S_OPTIONS) {
        screen_show(SCREEN_OPTIONS, 0);
        return;
    }
    if (screen == SCREEN_STATUS || screen == SCREEN_SIGNAL)
        return;
    if (screen == SCREEN_OPTIONS) {
        option_select(row);
        page_redraw();
        return;
    }
    if (screen == SCREEN_HDR || screen == SCREEN_BACKLIGHT) {
        sub_select(row);
        page_redraw();
        return;
    }
    if (row == H_HDR_SCREEN || row == H_BACKLIGHT) {
        screen_show(row == H_HDR_SCREEN ? SCREEN_HDR : SCREEN_BACKLIGHT, 0);
        return;
    }
    if (row == H_PATTERNS) {
        screen_show(SCREEN_PATTERNS, 0);
        return;
    }
    if (row == H_STATUS) {
        status_refresh();
        screen_show(SCREEN_STATUS, 0);
        return;
    }
    if (row == H_SIGNAL) {
#if defined(DEVLOAD)
        screen_show(SCREEN_DEV, 0);
#elif defined(CALSTORE)
        screen_show(SCREEN_CAL, 0);
#else
        signal_read();
        screen_show(SCREEN_SIGNAL, 0);
#endif
        return;
    }
    if (row == H_MASTER) {
        master_on = !master_on;
        if (!master_on)
            features_off();
    } else if (row == H_BACK) {
        master_on = 0;
        features_off();
#ifdef CALSTORE
        cal_forget(); /* "Back to stock" also clears a saved choice */
#endif
#ifdef LIVECAL
    } else if (row == H_HDR && master_on) {
        screen_show(SCREEN_MODES, mode_row());
        return;
#else
    } else if (row == H_HDR && master_on) { /* Stock, Reference, Reference zoned, Pleasing, Calibrated */
        static const uint8_t next[] = {HDR_REFERENCE, HDR_STOCK, HDR_ZONED, HDR_PLEASING, HDR_CALIBRATED};
        hdr_mode_set(next[hdr_mode() % 5u]);
#endif
    } else if (row == H_LATENCY && master_on) {
        lag_set(!lag_on);
    }
    page_redraw();
}
