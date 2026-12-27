/* "Fixes and options", under Status: each fix on or off (on after every start; not under the master switch), then the
 * two options (stock after every start; under it, like every feature). */
#include "menu.h"
#include "fixes.h"

enum { O_OVERSCAN = FIXES, O_PIXCOMP, O_UNIFORMITY, O_SDR_DIM, O_STEPS };

void option_text(uint32_t row, char *out) {
    static const char *const names[FIXES] = {"Fix DDC input: ", "Fix factory reset: ", "Fix standby: ",
                                             "Fix FreeSync 49-62: "};
    if (row < FIXES)
        put(put(out, names[row]), fix_missing(row) ? "in flash" : FIX_BYTE[row] ? "On" : "Off");
    else if (row == O_OVERSCAN)
        put(out, overscan_off() ? "Overscan: Off [exp]" : "Overscan: Stock");
    else if (row == O_PIXCOMP)
        put(out, pixcomp_on() ? "Pixel comp: On [exp]" : "Pixel comp: Off [exp]");
    else if (row == O_UNIFORMITY)
        put(out, uniformity_on() ? "Uniformity in HDR: On [exp]" : "Uniformity in HDR: Off [exp]");
    else if (row == O_SDR_DIM) {
        static const char *const dim[SDR_CHOICES] = {"Off", "Accurate", "Deep"};
        put(put(put(out, "SDR dimming: "), dim[sdr_dim_choice()]), " [exp]");
    } else
        put(out, steps_on() ? "Fine steps: On [exp]" : "Fine steps: Off [exp]");
}

uint32_t option_greyed(uint32_t row) {
    if (row < FIXES)
        return fix_missing(row);
    return !master_on || (row == O_SDR_DIM && hdr_active());
}

void option_select(uint32_t row) {
    if (option_greyed(row))
        return;
    if (row < FIXES)
        fix_toggle(row);
    else if (row == O_OVERSCAN)
        overscan_set(!overscan_off());
    else if (row == O_PIXCOMP)
        pixcomp_set(!pixcomp_on());
    else if (row == O_UNIFORMITY)
        uniformity_set(!uniformity_on());
    else if (row == O_SDR_DIM)
        sdr_dim_set((sdr_dim_choice() + 1u) % SDR_CHOICES);
    else
        steps_set(!steps_on());
}
