/* The "3D LUT" screen: the choice for the current input, why it is or is not on screen, Save, and Keep or Revert. */
#include "cal.h"
#ifdef LIVECAL
#define SHOWN() cal_shown()
#else
#define SHOWN() cal_choice()
#endif

#define C_CHOICE 0u
#define C_STATE 1u
#define C_SAVE 2u
#define C_KEEP 3u
#define C_REVERT 4u

void cal_text(uint32_t row, char *out) {
    static const char *const choices[] = {"Stock", "Calibrated", "Test 1", "Test 2", "Test 3", "Test 4",
#ifdef LIVECAL
                                          "Sent",    "Data",
#endif
    };
    static const char *const reasons[] = {
        "Stock picture",       "Applied",          "Loading",          "Waits for HDR",    "No calibration",
        "Block damaged",       "Block version",    "Other firmware",   "Other monitor",    "Too far off",
        "Contrast differs",    "Uniformity differs", "Off in PIP/PBP", "Needs HDR Normal", "HDR row is on",
        "Suspended: no finish", "No memory",
    };
    switch (row) {
    case C_CHOICE:
        put(put(put(out, "3D LUT: "), choices[SHOWN() % (sizeof choices / sizeof *choices)]), " [exp]");
        return;
    case C_STATE:
        put(out, reasons[cal_reason() % (sizeof reasons / sizeof *reasons)]);
        return;
    case C_SAVE:
        put(out, CAL_VERIFIED ? "Save choice" : "Save: not verified");
        return;
    case C_KEEP:
        if (cal_keep_left())
            put(put_number(put(out, "Keep this? "), cal_keep_left()), " s");
        else
            put(out, "Keep: not asked");
        return;
    default:
        put(out, "Revert to stock");
    }
}

uint32_t cal_row_greyed(uint32_t row) {
    if (row == C_CHOICE)
        return !master_on;
    if (row == C_SAVE)
        return !CAL_VERIFIED || cal_choice() > CAL_ON;
    return row == C_STATE || (row == C_KEEP && !cal_keep_left());
}

void cal_row_select(uint32_t row) {
    if (row == C_CHOICE && master_on)
        cal_choose();
    else if (row == C_SAVE)
        cal_save();
    else if (row == C_KEEP)
        cal_keep();
    else if (row == C_REVERT)
        cal_revert();
    page_redraw();
}

/* The state and the countdown change by themselves; while the prompt runs the menu does not time out. */
void cal_screen_tick(void) {
    static uint32_t shown;
    if (screen != SCREEN_CAL || !page_active())
        return;
    const uint32_t now = cal_reason() << 8 | cal_keep_left() << 16 | cal_choice();
    if (cal_keep_left())
        fw_osd_timer_reload();
    if (now != shown && page_shown(ROW(0))) {
        shown = now;
        page_redraw();
    }
}
