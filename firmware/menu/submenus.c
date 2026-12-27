/* The "HDR screen" and "Backlight" screens, and the repaint of rows that change by themselves. */
#include "menu.h"

#ifndef HEAT_FALLBACK
#define HEAT_FALLBACK (*(volatile const uint8_t *)0x0046bb8eu) /* stock's thermal fallback: dimming off, brightness 75 */
#endif

enum { R_TONE, R_HLG, R_LOOK, R_LIMIT, R_HDR_ROWS };
enum { B_DIMMING, B_RESPONSE, B_HIGHLIGHTS, B_ZONES, B_HEAT, B_ROWS };

uint32_t sub_rows(void) { return screen == SCREEN_HDR ? R_HDR_ROWS : B_ROWS; }

static void hdr_text(uint32_t row, char *out) {
    static const char *const tones[] = {"Stock", "Roll-off", "Clip"};
    static const char *const looks[] = {"Natural", "Lively", "Vivid"};
    const uint32_t mode = hdr_mode(), tone = (hdr_choice() & 3u) % 3u;
    switch (row) {
    case R_TONE:
        if (mode == HDR_PLEASING)
            put(put(out, "Tone: "), tone ? tones[tone] : "Auto (Roll-off)");
        else if (mode == HDR_REFERENCE || mode == HDR_ZONED)
            put(out, "Tone: Clip");
        else
            put(put(put(out, "Tone: "), tones[tone]), " [exp]");
        return;
    case R_HLG:
        put(put(put(out, "HLG: "), hdr_choice() & 0x10u ? "On" : "Off"), " [exp]");
        return;
    case R_LOOK:
        put(put(put(out, "Look: "), looks[hdr_look() % 3u]), " [exp]");
        return;
    default: /* what bounds the peak; not a setting */
#ifdef LIVECAL /* each Reference mode has its own, and the data may set it */
        if (mode == HDR_REFERENCE || mode == HDR_ZONED) {
            put(put_number(put(out, "Limit: "), hdr_limit(mode)), " nit");
            return;
        }
#endif
        put(out, mode == HDR_REFERENCE || mode == HDR_ZONED ? "Limit: 330 nit"
                 : mode == HDR_PLEASING                     ? "Limit: stock Vivid"
                                                            : "Limit: none");
    }
}

static void backlight_text(uint32_t row, char *out) {
    static const char *const names[] = {"Dimming: ", "Response: ", "Highlights: "};
    static const char *const values[3][3] = {{"Auto", "On", "Uniform"}, {"Auto", "Stock", "Fast"},
                                             {"Auto", "Stock", "Boost"}};
#ifdef LIVECAL /* what is in force on the picture, not what the chosen mode would do */
    const char *const now = !hdr_active() ? "SDR, stock" : backlight_uniform() ? "uniform" : "on";
    if (row == B_ZONES) {
        put(out, !hdr_active() ? "Zones: SDR, stock" : backlight_uniform() ? "Zones: all full" : "Zones: moving");
        return;
    }
    if (row == B_DIMMING && backlight[row] % 3u == BL_AUTO) {
        put(put(put(out, "Dimming: Auto ("), now), ")");
        return;
    }
#else
    if (row == B_ZONES) {
        put(out, hdr_active() ? "Zones: running" : "Zones: SDR, stock");
        return;
    }
#endif
    if (row == B_HEAT) {
        put(out, HEAT_FALLBACK ? "Heat fallback: active" : "Heat fallback: no");
        return;
    }
    out = put(out, names[row]);
    if (backlight_greyed(row) == BL_GREY_FORBIDDEN) {
        put(out, "Stock (fixed)");
        return;
    }
    const uint32_t value = backlight[row] % 3u;
    out = put(out, values[row][value]);
    if (value == BL_AUTO)
        put(put(put(out, " ("), values[row][backlight_auto(row) % 3u]), ")");
}

void sub_text(uint32_t row, char *out) {
    if (screen == SCREEN_HDR)
        hdr_text(row, out);
    else
        backlight_text(row, out);
}

uint32_t sub_greyed(uint32_t row) {
    const uint32_t mode = hdr_mode();
    if (screen == SCREEN_BACKLIGHT)
        return row >= B_ZONES || !master_on || backlight_greyed(row);
    if (!master_on || row == R_LIMIT)
        return 1;
    if (row == R_LOOK)
        return mode != HDR_PLEASING;
    return row == R_TONE && mode != HDR_STOCK && mode != HDR_PLEASING; /* no effect on stock Normal */
}

void sub_select(uint32_t row) {
    if (sub_greyed(row))
        return;
    if (screen == SCREEN_BACKLIGHT) {
        backlight_next(row);
        return;
    }
    const uint32_t choice = hdr_choice();
    if (row == R_TONE && hdr_mode() == HDR_PLEASING) /* Auto and Roll-off are the same there */
        hdr_choice_set((choice & ~3u) | ((choice & 3u) == 2u ? 0 : 2u));
    else if (row == R_TONE)
        hdr_choice_set((choice & ~3u) | ((choice & 3u) + 1u) % 3u);
    else if (row == R_HLG)
        hdr_choice_set(choice ^ 0x10u);
    else
        hdr_look_set((hdr_look() + 1u) % 3u);
}

/* The picture state the rows show: a change repaints them. */
void sub_tick(void) {
    static uint32_t shown;
    if ((screen != SCREEN_HOME && screen != SCREEN_HDR && screen != SCREEN_BACKLIGHT) || !page_active() ||
        !page_shown(ROW(0)))
        return;
    uint32_t now = hdr_active() | HEAT_FALLBACK << 1 | (lag_on && lag_engaged()) << 9;
#ifdef LIVECAL
    now |= backlight_uniform() << 10;
#endif
    if (now != shown) {
        shown = now;
        page_redraw();
    }
}
