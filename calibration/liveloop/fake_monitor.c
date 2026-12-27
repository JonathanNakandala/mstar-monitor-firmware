/* What fake.py puts in place of the rest of the menu block and of stock, around the firmware's own live_proto.c,
 * settings.c, store.c and stages.c. A setter does here what matters to a caller: the value, and stock's reload. */
#include <stdint.h>
#include <stdlib.h>
#include "block.h"
#include "livecal/cube.h"
#include "devload.h"
uint8_t t_rom[2][0x10000], t_reg[256][256];
uint32_t live_loads, live_applied, live_loaded_mode, t_changed, t_mode, t_hdr, t_choice, t_look = LOOK_LIVELY;
uint32_t t_vivid;   /* stock's Smart HDR is on Vivid, else on Normal */
uint32_t t_repaint; /* times the open screen was painted again */
uint32_t t_stuck;   /* the zone step of the interrupt does not reach us */
volatile uint32_t backlight[BL_COUNT], zones_full;
struct dl dev;
void t_stock_load(void);
void t_cube_reset(void);

void live_changed(void) {
    live_loads = live_applied = 0;
    live_stages_clear();
    t_changed = 1;
}
uint32_t hdr_mode(void) { return t_mode; }
uint32_t hdr_choice(void) { return t_choice; }
uint32_t hdr_look(void) { return t_look; }
uint32_t hdr_mode_free(uint32_t mode) { return !mode || (mode == HDR_PLEASING) == t_vivid; }
void hdr_mode_set(uint32_t mode) {
    live_stages_leave();
    t_mode = mode;
    t_changed = 1;
}
void hdr_choice_set(uint32_t value) {
    t_choice = value;
    t_changed = 1;
}
void hdr_look_set(uint32_t look) {
    t_look = look;
    t_changed = 1;
}
void backlight_set(uint32_t which, uint32_t value) { backlight[which] = value; }
uint32_t backlight_uniform(void) {
    const uint32_t row = backlight[BL_DIMMING];
    return t_hdr && (row ? row == BL_DIM_UNIFORM : t_mode == HDR_REFERENCE);
}
uint32_t backlight_fast(void) { return t_hdr && !backlight_uniform() && backlight[BL_RESPONSE] == BL_FAST; }
uint32_t backlight_boost(void) { return t_hdr && !backlight_uniform() && backlight[BL_HIGHLIGHTS] == BL_BOOST; }
uint32_t backlight_greyed(uint32_t which) {
    return !t_hdr ? BL_GREY_SDR : which != BL_DIMMING && backlight_uniform() ? BL_GREY_UNIFORM : 0;
}
void features_off(void) {
    for (uint32_t i = 0; i < BL_COUNT; i++)
        backlight[i] = BL_AUTO;
    t_choice = 0;
    t_look = LOOK_LIVELY;
    hdr_mode_set(HDR_STOCK);
}
void live_stock(void) { features_off(); }
void live_menu_changed(void) { t_repaint++; }
uint32_t live_others(void) { return 0; }
void live_identity_page(uint8_t *reply) {
    static const uint8_t page[13] = {3, 0, 0, 0, 0, 7, 0, 0, 0x36, 0x7f, 0x80, 0, 0};
    reply[2] = LV_PAGE_IDENTITY;
    for (uint32_t i = 0; i < sizeof page; i++)
        reply[3 + i] = page[i];
    if (t_vivid)
        reply[13] = 0x90;
}
void live_look(struct live_view *v) {
    zones_full = backlight_uniform() && !t_stuck;
    v->mode = t_mode;
    v->hdr = t_hdr;
    v->shown = t_mode && t_hdr;
    v->look = t_look;
    v->loads = live_loads;
    v->applied = live_applied;
    v->backlight = (backlight_uniform() ? LS_UNIFORM : 0) | (backlight[BL_DIMMING] ? LS_DIM_SET : 0);
}

/* stock loads its HDR tables */
void t_load(void) {
    t_changed = 0;
    if (!t_hdr)
        return;
    t_stock_load();
    live_loaded_mode = t_mode;
    if (t_mode) {
        live_loads++;
        live_applied = store_crc();
    }
}
void t_reset(void) {
    dev = (struct dl){0};
    for (uint32_t i = 0; i < BL_COUNT; i++)
        backlight[i] = BL_AUTO;
    t_choice = t_vivid = t_repaint = t_stuck = 0;
    t_look = LOOK_LIVELY;
    store_flash_load();
    while (store_loading())
        store_step();
    live_changed();
    t_cube_reset();
}
struct dl *t_dev(void) { return &dev; }

/* The menu's cal.c and cal_load.c, as far as a message sees them. */
uint32_t t_identity[CUBE_WORDS], t_words[CUBE_WORDS]; /* identity: filled by fake.py; words: the table chosen */
static struct cube_view t_cal;
void *stock_heap_alloc(uint32_t bytes) { return malloc(bytes); }
uint32_t live_cal_select(uint32_t what, uint32_t flags) {
    if (what > CUBE_CHOOSE_SENT || (flags & ~CUBE_WITH_MODE))
        return DL_E_SIZE;
    if (what == CUBE_CHOOSE_SENT && !cube_generation())
        return DL_E_ORDER;
    t_cal.choice = (uint8_t)(!what ? 0 : what == CUBE_CHOOSE_SENT ? 6 : what + 1u);
    t_cal.by_message = what != 0;
    t_cal.with_mode = (uint8_t)(flags & CUBE_WITH_MODE);
    return DL_E_NONE;
}
void live_cal_release(void) {
    if (t_cal.by_message)
        t_cal = (struct cube_view){0, 0, 0, 0, 0, t_cal.downloads};
}
/* stock's download: R_APPLIED, R_WAITING or R_HDR_ROW of cal.h, and what it took */
static void t_download(void) {
    const uint32_t way = !t_mode || (t_cal.with_mode && (t_mode == HDR_REFERENCE || t_mode == HDR_ZONED));
    const uint8_t taken = t_cal.choice && t_hdr && way
                              ? (uint8_t)(t_cal.choice == 6 ? 6 : t_cal.choice) : 0;
    t_cal.reason = !t_cal.choice ? 0 : !way ? 14 : t_hdr ? 1 : 3;
    t_cal.taken = taken;
    if (taken) {
        t_cal.downloads++;
        if (taken == 6)
            cube_expand(t_words);
    }
}
void live_cal_view(struct cube_view *v) {
    t_download();
    *v = t_cal;
}
void t_cube_reset(void) {
    t_cal = (struct cube_view){0, 0, 0, 0, 0, 0};
    cube_release();
}
