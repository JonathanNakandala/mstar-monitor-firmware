/* What the calibrated mode does on every main loop pass: load, guard the first apply, ask for a download. Included by cal.c,
 * after its state. */
static void load_tick(void) {
    const uint32_t c = SELECTED();
#ifdef LIVECAL
    if (c == CAL_STORED) {
        stored_ready();
        return;
    }
    if (c == CAL_SENT) {
        if (cal_table_state.holds != holds_for(c)) {
            cal_load_sent(holds_for(c));
            load_tried = 0;
        }
        return;
    }
#endif
    if (c >= CAL_TEST1) {
        if (cal_table_state.holds != holds_for(c)) {
            cal_load_test(c - CAL_TEST1);
            load_tried = 0; /* the block's table is gone: another input may want it back */
        }
        return;
    }
    if (c == CAL_ON && cal_table_state.holds != HOLDS_BLOCK && !cal_loading() && !load_tried) {
        load_tried = 1;
        cal_load_block();
    }
    cal_load_step();
}

/* The first apply of a saved choice, the 30 s after it, and the prompt. */
static void safety_tick(uint32_t now) {
    if (want_mark && gate() == R_OFF) {
        want_mark = 0;
        if (cal_marker_write(1)) {
            marked = marker_live = 1;
            marked_at = now;
        } else {
            cal_off(); /* no marker, no saved choice */
        }
    }
    if (marker_live && now - marked_at >= CAL_MARK_TICKS && cal_marker_write(0))
        marker_live = 0;
    const uint32_t i = input();
    if (on_screen == HOLDS_BLOCK && HDR_ACTIVE == 1 && choice[i] == CAL_ON && !prompt) {
        const uint32_t block = cal_table_state.header->crc;
        if (!(confirmed[i] && confirmed_block == block) && !(saved[i] == CAL_ON && saved_block == block)) {
            prompt = 1;
            prompt_at = now;
            prompt_input = i;
        }
    }
    if (prompt && now - prompt_at >= CAL_KEEP_TICKS)
        cal_revert();
}

/* What the download last took against what it should take now: a difference asks stock to build its tables again. */
static void download_tick(void) {
    if (HDR_ACTIVE != 1) {
        on_screen = HOLDS_NOTHING; /* the next entry downloads; what the block keeps meanwhile is not handled */
        requested = 0xff;
        return;
    }
#ifdef LIVECAL
    if (!live()) { /* right after a start: a download now would take stock's, so ask once it can take ours */
        requested = 0xff;
        return;
    }
#endif
    const uint32_t c = SELECTED();
    const uint32_t wanted = c && gate() == R_OFF && !needs_mark() ? cal_table_state.holds : HOLDS_NOTHING;
    if (wanted == on_screen) {
        requested = 0xff;
    } else if (wanted != requested) {
        requested = wanted;
        REAPPLY = 1;
    }
}
