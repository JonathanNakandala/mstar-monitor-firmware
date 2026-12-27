/* HDR modes, HDR tone and HLG: the recipes' code (recipes/hdr_modes and hdr_tone), with their state in this block and DDC
 * able only to switch a feature off. On top of the recipe: "Reference zoned", "Pleasing" (on stock Vivid) and the curves
 * (curves.c). What the modes do: docs/dell-up2718q/hdr-modes.md. */
#include "block.h"
#include "fixes.h"
#ifdef CALSTORE
#include "cal.h"
#define VCP_CAL_FORGET 0xffffu /* Set VCP E7: clear the saved choices; may only turn things off */
#endif

#define MODES_STATE_EXTERNAL
#ifdef LIVECAL
#define MODES_DATA_EXTERNAL
#endif
#define MODE_LAST HDR_PLEASING
#define PROFILE_INDEX(mode) ((mode) == HDR_ZONED ? HDR_REFERENCE - 1u : (mode) - 1u)
#define MODE_SETTING_OK(mode) setting_ok(mode)
static uint32_t setting_ok(uint32_t mode);
#ifdef LIVECAL
#define MODES_LOADED() ((void)0) /* read once, at the start (livecal/apply.c) */
#else
#define MODES_LOADED() tables_loaded()
static void tables_loaded(void);
#endif
#include "../recipes/hdr_modes/modes.c"
#include "curves.c"

static struct state state;
static uint32_t look_choice; /* LOOK_* + 1; 0: the default */

struct state *state_get(void) { return live() ? &state : 0; }
struct state *state_ensure(void) { return state_get(); }

#define NORMAL_ROW 427u
#define VIVID_ROW 430u
#define ACTION_SELECT 0x2b2u
#define VCP_MANAGER 0xeau
#define MANAGER_SKIP 0xfe40u
uint32_t orig_osd_main_menu_action_dispatcher(uint32_t action);

uint32_t vivid_set(void) { return (SETTINGS[S_SMART_HDR] & 0x90u) == 0x90u; }
static uint32_t setting_ok(uint32_t mode) { return mode == HDR_PLEASING ? vivid_set() : normal_set(); }

#ifdef LIVECAL
uint32_t hdr_mode_free(uint32_t mode) { return !mode || setting_ok(mode); }
#endif
uint32_t hdr_mode(void) { return state.mode; }
uint32_t hdr_choice(void) { return CHOICE; }
uint32_t hdr_look(void) { return look_choice ? look_choice - 1u : LOOK_LIVELY; }
uint32_t hdr_active(void) { return HDR_ACTIVE == 1; }
uint32_t hdr_on_screen(void) { return modes_on_screen(); }

void hdr_look_set(uint32_t look) {
    if (look != hdr_look())
        REAPPLY = 1;
    look_choice = look + 1u;
}

/* Turns on the stock Smart HDR entry the mode sits on, by that row's own "select". Stock saves it and closes the menu. */
static void stock_setting(uint32_t row) {
    const uint16_t focus = stock_focus_window;
    stock_focus_window = (uint16_t)row;
    orig_osd_main_menu_action_dispatcher(ACTION_SELECT);
    if (stock_focus_window == row)
        stock_focus_window = focus;
}

void hdr_mode_set(uint32_t mode) {
#ifdef LIVECAL
    if (mode != state.mode)
        live_stages_leave();
#endif
    if (mode) {
        hooks_install(G_ZONES | G_DDC | G_LUT | G_MODES | G_DIM);
        if (mode == HDR_PLEASING)
            hooks_install(G_TONE);
    }
    modes_select(mode);
    /* Vivid's loader does not run stock's Normal one, so a pinned contrast is given back here. */
    if ((mode == HDR_PLEASING || !mode) && state.pinned && HDR_ACTIVE == 1) {
        state.pinned = 0;
        contrast_apply(FW_STORED_CONTRAST());
    }
    if (mode && !setting_ok(mode))
        stock_setting(mode == HDR_PLEASING ? VIVID_ROW : NORMAL_ROW);
}

void hdr_choice_set(uint32_t value) {
    if (value)
        hooks_install(G_DDC | G_LUT | G_TONE);
    choice_set(value);
}

/* In place of the stock parser call. Turning a feature on happens at the monitor: a Set with any other value than 0
 * goes to the parser alone, which ignores E7 and EF. FE40 is about to stop the calls: leave mode 9 first, and turn
 * pixel compensation, uniformity in HDR, SDR dimming and fine steps off. */
uint32_t block_ddc(uint32_t port) {
    volatile const uint8_t *f = (volatile const uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    const uint32_t type = f[1], code = f[2], value = ((uint32_t)f[3] << 8) | f[4];
    if (live() && type == 0x03 && code == VCP_MANAGER && value == MANAGER_SKIP) {
        if (lag_on)
            lag_set(0);
        if (pixcomp_on())
            pixcomp_set(0);
        uniformity_set(0);
        sdr_dim_set(SDR_OFF); /* these hooks do not test the manager: the word is their gate */
        steps_set(0);
#ifdef LIVECAL
        live_stages_leave();
#endif
    }
#ifdef CALSTORE
    if (live() && type == 0x03 && code == VCP_HDR_MODE) {
        if (!value)
            cal_off();
        else if (value == VCP_CAL_FORGET)
            cal_forget();
    }
#endif
#ifdef LIVECAL /* E7 is stock's own USB selection, get and set: left alone. The mode has a message of its own (B5) */
    if (code == VCP_HDR_MODE)
        return PARSER(port);
#endif
    if (!live() || (type == 0x03 && value && (code == VCP_HDR_MODE || code == VCP_HDR_TONE)))
        return PARSER(port);
    return modes_ddc_dispatch(port);
}

void block_build_lut(uint32_t *lut) {
    const uint32_t mode = modes_selected();
    if (mode && EOTF_APPLIED == 2) {
        if (mode == HDR_PLEASING && CLIP_ON) {
            pleasing_build(lut, hdr_look());
            return;
        }
        if (mode != HDR_PLEASING && !CLIP_ON && normal_build(lut, mode))
            return;
    }
    modes_build_lut(lut);
}

/* Stock's sanitiser replaces the whole record of a source it distrusts; keep what it sent. */
uint32_t block_sanitise(uint8_t *record) {
    if (live()) {
        raw_master = *(const uint16_t *)(record + 0x16);
        raw_maxcll = *(const uint16_t *)(record + 0x1a);
    }
    return tone_sanitise(record);
}

/* The two stock calls of the source primaries routine . Stock takes the
 * mastering display's primaries unless the colorimetry says BT.2020 in one form, which RGB over DisplayPort cannot; its
 * other choice, by colorimetry alone, falls back to BT.709. PQ in this mode is BT.2020 whatever the source says, so
 * stock gets the record with BT.2020's primaries and D65 in it, and is told to use the record. */
#define FW_PRIMARIES ((uint32_t (*)(void *, uint32_t, const void *, uint32_t))0x2b5782u)
#define RECORD_WORDS 8u      /* covers what the routine reads: +6..+0x15 */
#define RECORD_CHROMA 3u     /* halfword index of +6: x, y of red, green, blue and white, in 0.00002 */
uint32_t block_primaries(void *out, uint32_t window, const void *metadata, uint32_t container) {
    static const uint16_t bt2020[8] = {35400, 14600, 8500, 39850, 6550, 2300, 15635, 16450};
    if (!live() || modes_selected() != HDR_PLEASING)
        return FW_PRIMARIES(out, window, metadata, container);
    union {
        uint32_t word[RECORD_WORDS];
        uint16_t half[2u * RECORD_WORDS];
    } record;
    for (uint32_t i = 0; i < RECORD_WORDS; i++)
        record.word[i] = ((const uint32_t *)metadata)[i];
    for (uint32_t i = 0; i < 8u; i++)
        record.half[RECORD_CHROMA + i] = bt2020[i];
    return FW_PRIMARIES(out, window, &record, 0);
}

/* The two hooks the recipes declare as "before". */
void orig_fn_2b6265(uint32_t unused, uint32_t enter);
void block_hdr_switch(uint32_t unused, uint32_t enter) {
#ifdef LIVECAL
    if (!enter)
        live_stages_leave();
#endif
    modes_hdr_switch(unused, enter);
    orig_fn_2b6265(unused, enter);
}

void orig_fn_216925(uint32_t port, uint32_t blocks, uint8_t *edid);
void block_edid_load(uint32_t port, uint32_t blocks, uint8_t *edid) {
    if (live())
        tone_edid_load(port, blocks, edid);
    orig_fn_216925(port, blocks, edid);
}

#ifdef LIVECAL
extern uint32_t start_flags, master_on;
#include "../livecal/stages.c"
#include "../livecal/apply.c"
#endif
