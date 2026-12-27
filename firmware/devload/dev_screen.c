/* The rows of Custom > Developer mode. Only the first one does anything, and only when held (dev_glue.c). */
#include "menu.h"
#include "dev.h"

const char *dev_title(void) { return dev.state == DL_DISARMED ? 0 : "DEVELOPER MODE"; }

uint32_t dev_greyed(uint32_t row) {
    return row != D_ARM || !master_on || (start_flags & FLAG_SAFE);
}

void dev_text(uint32_t row, char *out) {
    static const char *const states[] = {"Off", "Armed", "Receiving", "Loaded"};
    static const char *const programs[] = {"none", "tick", "value", "curve"};
    static const char *const results[] = {"OK", "bad instruction", "bad address", "misaligned", "out of fuel",
                                          "bad call"};
    switch (row) {
    case D_ARM:
        if (!master_on)
            put(out, "Turn Custom features on");
        else if (start_flags & FLAG_SAFE)
            put(out, "Not in safe mode");
        else
            put(out, dev.state == DL_DISARMED ? "Hold SELECT 3 s: arm" : "Armed (hold: disarm)");
        return;
    case D_STATE:
        out = put(put(out, "State: "), states[dev.state & 3u]);
        if (dev.state == DL_RECEIVING)
            put_number(put(put_number(put(out, " "), dev.received), "/"), dev.expected_len);
        return;
    case D_PROGRAM:
        put(put(out, "Program: "), programs[dev.hook & 3u]);
        return;
    case D_VALUE:
        put_number(put(out, "Value: "), dev.value);
        return;
    case D_LAST:
        put(put(out, "Last run: "), dev.runs ? results[dev.last_run % 6u] : "-");
        return;
    case D_FAULTS:
        put(put_number(put(out, "Faults: "), dev.faults), " of 3");
        return;
    case D_LOG:
        out = put(out, "Log: ");
        if (dev.log_count)
            put_number(out, dev.log[(dev.log_count - 1u) % DL_LOG]);
        else
            put(out, "-");
        return;
    default:
        put(out, !dev_curve_applied ? "Curve: off" : hdr_active() ? "Curve: on this screen" : "Curve: needs HDR");
    }
}
