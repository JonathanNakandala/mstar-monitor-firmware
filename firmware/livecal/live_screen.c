/* The rows of Custom > Live calibration. The first one acts when held (devload/arm.c), the last one opens the 3D table
 * tests; the rest say what the monitor holds. */
#include "menu.h"
#include "dev.h"

const char *dev_title(void) { return dev.state == DL_DISARMED ? 0 : "LIVE CALIBRATION"; }

uint32_t dev_greyed(uint32_t row) {
    if (row == D_TESTS)
        return !master_on;
    return row != D_ARM || !master_on || (start_flags & FLAG_SAFE);
}

void dev_select(uint32_t row) {
    if (row == D_TESTS && !dev_greyed(row))
        screen_show(SCREEN_CAL, 0);
}

/* From what the manager found when it chose. It checks the body of a copy only when it is about to run it, so of one
 * that waits no more is known than that its header is good. */
const char *other_copy(void) {
    const uint32_t other = MANAGER_WHICH ? 0 : 1u, why = MANAGER_WHY(other), first = COPY_MAGIC(other);
    if (start_flags & FLAG_ASIDE)
        return "set aside";
    if (!why)
        return "present";
    if (why == COPY_NOT_READ)
        return "not known";
    return why == COPY_NO_MAGIC && (!first || first == 0xffffffffu) ? "empty" : "not usable";
}

static char *put_hex(char *out, uint32_t value) {
    for (uint32_t i = 0; i < 8; i++)
        *out++ = "0123456789abcdef"[(value >> (28u - 4u * i)) & 15u];
    *out = 0;
    return out;
}

void dev_text(uint32_t row, char *out) {
    static const char *const states[] = {"Off", "Armed", "Receiving"};
    static const char *const sources[] = {"none", "stored, copy A", "stored, copy B", "live"};
    static const char *const modes[] = {"Stock", "Calibrated", "Reference", "Reference zoned", "Pleasing"};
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
        out = put(put(out, "State: "), states[dev.state % 3u]);
        if (dev.state == DL_RECEIVING)
            put_number(put(out, " "), dev.received);
        return;
    case D_DATA:
        put(put(out, "Data: "), sources[store_source() & 3u]);
        return;
    case D_CHECK:
        out = put(out, "Check: ");
        if (store_crc())
            put_hex(out, store_crc());
        else
            put(out, "-");
        return;
    case D_PICTURE:
        put(out, !hdr_mode()                                       ? "Picture: HDR mode is Stock"
                 : !hdr_on_screen()                                ? "Picture: waits for HDR"
                 : store_crc() && live_applied == store_crc()      ? "Picture: data applied"
                                                                   : "Picture: no data applied");
        return;
    case D_LOADS:
        put_number(put(out, "Loads since change: "), live_loads);
        return;
    case D_START:
        put(put(out, "Starts in: "), modes[store_start_mode() % 5u]);
        return;
    default:
        put(out, "3D table tests >");
    }
}
