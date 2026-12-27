/* The calibrated mode as a layer on stock HDR Normal (no stock setting is changed). One hook: where stock's
 * HDR table download takes the address of its identity table, ours is given instead while every gate passes. Any doubt
 * gives stock's. A choice is per input, Stock after every start unless a CAL_VERIFIED build saved it. */
#include "cal_load.h"
#ifdef LIVECAL
#include "../livecal/cube.h"
#include "devload.h"
#include "../livecal/live.h"
#endif

#define WINDOW0_PORT (*(volatile const uint8_t *)0x004ed994u)
#define SETTINGS (*(volatile const uint8_t *const *)0x003bfd70u)
#define HDR_ACTIVE (*(volatile const uint8_t *)0x00473650u)
#define REAPPLY (*(volatile uint8_t *)0x004735e4u) /* stock: the next HDR pass rebuilds its tables */
#define STOCK_TABLE ((const uint32_t *)0x004007d8u)
#define FW_STORED_CONTRAST ((uint32_t (*)(void))0x267386u)
#define S_PIP 0xc56u
#define S_HDR 0xc3cu
#define S_UNIFORMITY 0xc3fu /* bit 6: compensation active */

volatile uint32_t cal_why; /* cal_reason(), for tests and a debugger */

static uint8_t choice[CAL_INPUTS], from_saved[CAL_INPUTS], confirmed[CAL_INPUTS];
static uint32_t confirmed_block, load_tried, on_screen, requested, want_mark, marked, marker_live, marked_at;
static uint32_t prompt, prompt_at, prompt_input, suspended, saved_block;
static uint8_t saved[CAL_INPUTS];
#ifdef LIVECAL
static uint8_t by_message[CAL_INPUTS], with_mode[CAL_INPUTS], downloads;
#endif

static uint32_t input(void) { return WINDOW0_PORT < CAL_INPUTS ? WINDOW0_PORT : 0u; }

uint32_t cal_choice(void) { return choice[input()]; }
#ifdef LIVECAL
static uint32_t selected(void); /* livecal/cal_msg.c: the choice, or the data's own table */
static void stored_ready(void);
#define SELECTED() selected()
#else
#define SELECTED() choice[input()]
#endif

static uint32_t holds_for(uint32_t c) {
#ifdef LIVECAL
    if (c == CAL_SENT)
        return HOLDS_SENT | cube_generation() << 8;
    if (c == CAL_STORED)
        return HOLDS_STORED | store_table_key(hdr_mode()) << 8;
#endif
    return c == CAL_ON ? HOLDS_BLOCK : HOLDS_TEST + c - CAL_TEST1;
}

static uint32_t hdr_row_in_the_way(void); /* the live build may let a message pass it (livecal/cal_msg.c) */

/* R_OFF: the table for the current choice may be given to the download. */
static uint32_t gate(void) {
    const uint32_t c = SELECTED();
    const volatile uint8_t *settings = SETTINGS;
    if (c == CAL_STOCK)
        return suspended ? R_SUSPENDED : R_OFF;
    if (settings[S_PIP] & 3u)
        return R_PIP;
    if ((settings[S_HDR] & 0x90u) != 0x80u)
        return R_NOT_NORMAL;
    if (hdr_row_in_the_way())
        return R_HDR_ROW;
    if (cal_table_state.holds != holds_for(c))
        return cal_loading() || cal_table_state.reason == R_OFF ? R_LOADING : cal_table_state.reason;
    if (c == CAL_ON) {
        const struct cal_header *h = cal_table_state.header;
        if (h->contrast != FW_STORED_CONTRAST())
            return R_CONTRAST;
        if (h->uniformity != ((settings[S_UNIFORMITY] >> 6) & 1u))
            return R_UNIFORMITY;
    }
    return R_OFF;
}

static uint32_t needs_mark(void) { return from_saved[input()] && !marked; }

/* In place of stock's "address of the identity table" (0x2b751a, called at 0x2b8eb8). */
const uint32_t *cal_table(void) {
    on_screen = HOLDS_NOTHING;
#ifdef LIVECAL
    stored_ready(); /* so that stock's first download after the data came already has it */
#endif
    if (!live() || SELECTED() == CAL_STOCK || gate() != R_OFF)
        return STOCK_TABLE;
    if (needs_mark()) {
        want_mark = 1; /* the marker first; the main loop then asks for another download */
        return STOCK_TABLE;
    }
    on_screen = cal_table_state.holds;
#ifdef LIVECAL
    downloads++;
#endif
    return cal_table_state.words;
}

uint32_t cal_reason(void) {
    const uint32_t why = gate();
    if (why != R_OFF || SELECTED() == CAL_STOCK)
        return why;
    return HDR_ACTIVE == 1 && on_screen ? R_APPLIED : R_WAITING;
}

void cal_off(void) {
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        choice[i] = from_saved[i] = 0;
#ifdef LIVECAL
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        by_message[i] = with_mode[i] = 0;
#endif
    prompt = 0;
    want_mark = 0;
    requested = 0xff;
}

static void choose(uint32_t i, uint32_t next) {
    if (suspended && next == CAL_ON) { /* chosen again by hand */
        cal_marker_write(0);
        suspended = 0;
    }
    choice[i] = (uint8_t)next;
    from_saved[i] = 0;
    confirmed[i] = 0;
    prompt = 0;
    load_tried = 0; /* a rewritten block is picked up */
    requested = 0xff;
    cal_load_stop();
#ifdef LIVECAL
    by_message[i] = with_mode[i] = 0;
#endif
    if (next)
        hooks_install(G_CAL | G_DDC);
}

void cal_choose(void) {
    const uint32_t i = input();
    choose(i, choice[i] >= CAL_CHOICES ? 0u : (choice[i] + 1u) % CAL_CHOICES);
}

void cal_revert(void) {
    const uint32_t i = prompt ? prompt_input : input();
    choice[i] = from_saved[i] = 0;
    prompt = 0;
    requested = 0xff;
}

void cal_save(void) {
    const uint32_t i = input(), c = choice[i];
    if (!CAL_VERIFIED || c > CAL_ON || (c == CAL_ON && cal_table_state.holds != HOLDS_BLOCK))
        return;
    if (c == CAL_ON && cal_table_state.header->flags & CAL_FLAG_TEST)
        return; /* a wrong table is never saved */
    struct cal_saved out;
    for (uint32_t k = 0; k < CAL_INPUTS; k++)
        out.hdr[k] = saved[k];
    out.hdr[i] = (uint8_t)c;
    out.block = c == CAL_ON ? cal_table_state.header->crc : saved_block;
    hooks_install(G_CAL | G_DDC);
    if (!cal_record_write(&out))
        return;
    saved[i] = out.hdr[i];
    saved_block = out.block;
}

void cal_keep(void) {
    if (!prompt || input() != prompt_input || cal_table_state.holds != HOLDS_BLOCK)
        return;
    prompt = 0;
    confirmed[prompt_input] = 1;
    confirmed_block = cal_table_state.header->crc;
    cal_save();
}

uint32_t cal_keep_left(void) {
    if (!prompt)
        return 0;
    const uint32_t age = fw_get_tick() - prompt_at;
    return age >= CAL_KEEP_TICKS ? 0 : (CAL_KEEP_TICKS - age + 999u) / 1000u;
}

void cal_forget(void) {
    cal_off();
    if (!CAL_VERIFIED)
        return;
    cal_record_clear();
    if (cal_marker_set())
        cal_marker_write(0);
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        saved[i] = 0;
    suspended = 0;
}

/* The factory reset turns the mode off. */
uint32_t orig_factory_reset_user_settings(uint32_t a, uint32_t b, uint32_t c, uint32_t d);
uint32_t cal_factory_reset(uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    if (live())
        cal_forget();
    return orig_factory_reset_user_settings(a, b, c, d);
}

void cal_start(void) {
    struct cal_saved found;
    requested = 0xff;
    if (!CAL_VERIFIED || !cal_record_read(&found))
        return;
    hooks_install(G_CAL | G_DDC);
    saved_block = found.block;
    uint32_t any = 0;
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        any |= saved[i] = found.hdr[i];
    if (!any)
        return;
    if (cal_marker_set()) { /* the last apply did not live 30 s: suspended, not erased */
        suspended = 1;
        return;
    }
    if (start_flags & FLAG_SAFE)
        return;
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        choice[i] = from_saved[i] = saved[i];
    master_on = 1;
}

uint32_t cal_pending(void) {
    const uint32_t i = input();
    return from_saved[i] && choice[i] == CAL_ON && (cal_loading() || !load_tried);
}

#include "cal_ticks.c"

void cal_tick(void) {
    load_tick();
    safety_tick(fw_get_tick());
    download_tick();
    cal_why = cal_reason();
    cal_screen_tick();
}

#ifdef LIVECAL
#include "../livecal/cal_msg.c"
#else
static uint32_t hdr_row_in_the_way(void) { return hdr_mode(); }
#endif
