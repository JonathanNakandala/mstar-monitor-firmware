/* The texts of the home screen and of Status. Included by screens.c, after its state. */
static uint32_t features_on(void) {
    const uint32_t choice = hdr_choice();
    return (hdr_mode() != 0) + ((choice & 3u) != 0) + ((choice & 0x10u) != 0) +
           ((backlight[BL_DIMMING] | backlight[BL_RESPONSE] | backlight[BL_HIGHLIGHTS]) != 0) + (lag_on != 0) +
           overscan_off() + pixcomp_on() + uniformity_on() + (sdr_dim_choice() != 0) + steps_on()
#ifdef CALSTORE
           + (cal_choice() != 0)
#endif
        ;
}

static void home_text(uint32_t row, char *out) {
#ifndef LIVECAL
    static const char *const hdr[] = {"Stock", "Calibrated", "Reference", "Reference zoned", "Pleasing"};
#endif
    switch (row) {
    case H_MASTER:
        put(put(out, "Custom features: "), master_on ? "On" : "Off");
        return;
    case H_HDR:
#ifdef LIVECAL
        put(put(put(out, "HDR: "), hdr[hdr_mode() % 5u]), " >");
#else
        put(put(put(out, "HDR: "), hdr[hdr_mode() % 5u]), " [exp]");
#endif
        return;
    case H_HDR_SCREEN:
        put(out, "HDR screen >");
        return;
    case H_BACKLIGHT:
        put(out, "Backlight >");
        return;
    case H_LATENCY: /* "waiting": on, and this source does not qualify */
        put(put(out, "Low latency: "), !lag_on ? "Off [exp]" : lag_engaged() ? "On [exp]" : "On (waiting)");
        return;
    case H_PATTERNS:
        put(out, "Test patterns >");
        return;
    case H_STATUS:
        put(out, "Status >");
        return;
    case H_SIGNAL:
#if defined(DEVLOAD)
        put(out, DEV_ENTRY_TEXT);
#elif defined(CALSTORE)
        put(out, "3D LUT >");
#else
        put(out, "Signal >");
#endif
        return;
    default:
        put(out, "Back to stock");
    }
}

static void status_text(uint32_t row, char *out) {
    switch (row) {
    case S_TRIES:
        out = put(out, "Tries left: ");
        out[0] = tries;
        out[1] = 0;
        return;
    case S_COPY:
        out = put(out, MANAGER_WHICH ? "Code: copy B, seq " : "Code: copy A, seq ");
        put_number(out, SLOT_SEQUENCE);
        return;
    case S_SAFE:
        put(out, start_flags & FLAG_SAFE ? "Safe mode: yes" : "Safe mode: no");
        return;
    case S_ASIDE:
#ifdef LIVECAL
        put(put(out, "Other copy: "), other_copy());
#else
        put(out, start_flags & FLAG_ASIDE ? "Other copy: set aside" : "Other copy: in use");
#endif
        return;
    case S_ON:
        put(put_number(put(out, "Features on: "), features_on()), " of " FEATURES);
        return;
#ifdef LIVECAL
    case S_HOURS:
        put_number(put(out, "Hours used: "), hours_used());
        return;
#endif
#ifdef SIGNAL_IN_STATUS
    case S_SIGNAL:
        put(out, "Signal >");
        return;
#endif
    case S_OPTIONS:
        put(out, "Fixes and options >");
        return;
    default:
        put(out, "Saved settings: none");
    }
}
