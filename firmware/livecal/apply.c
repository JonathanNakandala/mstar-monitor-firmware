/* How the live build's data reaches the picture. Included by menu/hdr.c, after the recipe's code.
 *
 * Reference and Reference zoned: the recipe's own hook after stock's loader of HDR Normal (modes_load_normal) and the PQ
 * table builder, unchanged: they ask store.c for the data and do not know where it came from.
 * Pleasing: stock's Vivid loader (0x2087d7) calls the matrix writer and the final table writer once each, inside its own
 * bracket. Those two calls get another target, which hands stock's writer our pointer in place of stock's.
 * Both run whenever stock loads its HDR tables, so live data is back on after a mode, signal or metadata change. */
uint32_t live_loads, live_applied, live_loaded_mode;

static void loaded(uint32_t mode) {
    stages_loaded();
    live_loads++;
    live_loaded_mode = mode;
    live_applied = mode && profile_of(&state, mode) ? store_crc() : 0;
}

void live_load_normal(uint32_t record) {
    modes_load_normal(record);
    loaded(modes_selected());
}

/* Pleasing's data, if the mode is on and its entry has what `flag` says. */
static const struct profile *vivid_data(uint32_t flag) {
    const struct profile *const p = modes_selected() == HDR_PLEASING ? profile_of(&state, HDR_PLEASING) : 0;
    return p && (p->flags & flag) ? p : 0;
}

void live_vivid_matrix(uint32_t window, const int16_t *matrix) {
    const struct profile *const p = vivid_data(HAS_MATRIX);
    FW_MATRIX(window, p ? p->matrix : matrix);
}

void live_vivid_final(uint32_t window, const uint8_t *const *channels) {
    const struct profile *const p = vivid_data(HAS_TABLE);
    if (p) {
        const uint8_t *const ours[3] = {p->table, p->table + 320, p->table + 640};
        FW_FINAL(window, ours);
    } else {
        FW_FINAL(window, channels);
    }
    loaded(modes_selected());
}

/* The data in force changed: stock builds its tables again on its next HDR pass, and ours follow. */
void live_changed(void) {
    const uint32_t from = store_source();
    state.loaded = from == LC_FLASH_A || from == LC_FLASH_B; /* what Get VCP E7 reports */
    live_loads = live_applied = 0;
    live_stages_clear();
    if (store_keeps_tables())
        hooks_install(G_CAL | G_DDC); /* cal.c gives it to stock's download under a Reference mode */
    if (state.mode)
        REAPPLY = 1;
}

void live_stock(void) { features_off(); }

void live_look(struct live_view *v) {
    v->mode = hdr_mode();
    v->hdr = hdr_active();
    v->shown = hdr_on_screen() != HDR_STOCK;
    v->look = hdr_look();
    v->loads = live_loads;
    v->applied = live_applied;
    v->backlight = (backlight_uniform() ? LS_UNIFORM : 0) | (backlight[BL_DIMMING] ? LS_DIM_SET : 0);
}

/* The stored data's start mode. Not in safe mode, and only if stock's Smart HDR setting is already the one the mode sits
 * on: a start never changes a stock setting. A start that dies of it is not reported healthy (the loader asks for a good
 * call 60 s after loading), so the next one is in safe mode. */
static void enter_start_mode(void) {
    const uint32_t mode = store_start_mode();
    if (!mode || (start_flags & FLAG_SAFE) || !setting_ok(mode))
        return;
    master_on = 1;
    hdr_mode_set(mode);
}

/* Data with tables comes into force some main-loop passes after the start; its mode waits for it. */
static uint32_t start_waits;

/* Once, at the block's start: the stored data, and the mode it asks to start in. */
void live_start(void) {
    store_flash_load();
    live_changed();
    start_waits = store_loading();
    if (!start_waits)
        enter_start_mode();
}

void live_load_tick(void) {
    if (!store_step())
        return;
    live_changed();
    if (start_waits && hdr_mode() == HDR_STOCK) /* a mode chosen meanwhile stands */
        enter_start_mode();
    start_waits = 0;
}
