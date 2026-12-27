/* The 3D table rows' choice by message (cube.h), through the same code as the rows. Included by menu/cal.c in the live
 * build, after its state. */
/* The row's choice by message, for the current input, through the same code. */
uint32_t live_cal_select(uint32_t what, uint32_t flags) {
    if (what > CUBE_CHOOSE_SENT || (flags & ~CUBE_WITH_MODE))
        return DL_E_SIZE;
    if (what == CUBE_CHOOSE_SENT && !cube_generation())
        return DL_E_ORDER;
    const uint32_t i = input();
    const uint32_t next = !what ? CAL_STOCK : what == CUBE_CHOOSE_SENT ? CAL_SENT : CAL_TEST1 + what - 1u;
    choose(i, next);
    if (next) {
        by_message[i] = 1;
        with_mode[i] = (uint8_t)(flags & CUBE_WITH_MODE);
    }
    return DL_E_NONE;
}

void live_cal_release(void) {
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        if (by_message[i]) {
            choice[i] = by_message[i] = with_mode[i] = 0;
            requested = 0xff;
        }
}

void live_cal_view(struct cube_view *v) {
    const uint32_t i = input();
    v->choice = choice[i];
    v->by_message = by_message[i];
    v->with_mode = with_mode[i];
    v->reason = (uint8_t)cal_reason();
    v->taken = (uint8_t)on_screen;
    v->downloads = downloads;
}

/* The table of the data in force belongs to the two Reference modes, as its matrix does, and needs no choice. A message
 * that asked for another table under a mode (CUBE_WITH_MODE) goes first. */
static uint32_t selected(void) {
    const uint32_t i = input(), mode = hdr_mode();
    if (!with_mode[i] && (mode == HDR_REFERENCE || mode == HDR_ZONED) && store_has_table(mode))
        return CAL_STORED;
    return choice[i];
}

uint32_t cal_shown(void) { return selected(); }

static void stored_ready(void) {
    if (selected() == CAL_STORED && cal_table_state.holds != holds_for(CAL_STORED)) {
        cal_load_stored(holds_for(CAL_STORED));
        load_tried = 0;
    }
}

/* The HDR row being on rules the table out, but for one case: a message asked for it under a Reference mode, which sits
 * on stock HDR Normal too. */
static uint32_t hdr_row_in_the_way(void) {
    const uint32_t mode = hdr_mode();
    if (selected() == CAL_STORED)
        return 0;
    if (with_mode[input()] && (mode == HDR_REFERENCE || mode == HDR_ZONED))
        return 0;
    return mode;
}
