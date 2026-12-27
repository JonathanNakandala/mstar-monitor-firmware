/* What "Calibrated" and "Reference" do. Both are Smart HDR Normal with, on top:
 *   matrix and final table   from a flash block, after stock has loaded its factory records (absent: factory stays)
 *   contrast                 the block's value (75 without one), not the user's stored one
 *   tone                     optional BT.2390 roll-off to the block's peak (hdr_tone's curve)
 *   backlight                Calibrated: a zone aims between the block average and maximum; Reference: all zones full,
 *                            which the stock power budget turns into one uniform duty (dimming strength 0 does the same)
 * The duty cap, the power budget and the thermal fallback come later in stock code and are not touched. No register
 * of the dimming block or the LED driver is written.
 *
 * Selected over DDC/CI with VCP E7 (0 stock, 1 Calibrated, 2 Reference) or the two menu rows. Held in RAM only.
 * hdr_tone (VCP EF) is included; its two bytes move from the code cave, which stock write-protects, into our block. */
#include "modes.h"

#define STATE_MAGIC 0x314d4448u /* "HDM1" */

#ifndef MODES_STATE_EXTERNAL /* an including build (firmware/menu) may hold the state itself */
struct state *state_get(void) {
    const uint32_t at = (uint32_t)PAGE1.windows;
    if (at == (uint32_t)stock_osd_window_records)
        return 0;
    struct state *s = (struct state *)(at + AT_STATE);
    return s->magic == STATE_MAGIC ? s : 0;
}

struct state *state_ensure(void) {
    if ((uint32_t)PAGE1.windows != (uint32_t)stock_osd_window_records)
        return state_get(); /* ours already, or someone else relocated the page: then we stay out */
    const uint32_t block = (uint32_t)stock_heap_alloc(BLOCK_BYTES);
    if (block == 0)
        return 0;
    /* a plain copy of the stock records, so the page is unchanged until the menu hook rebuilds it with our rows */
    for (uint32_t i = 0; i < STOCK_COUNT * 20u; i += 4)
        *(volatile uint32_t *)(block + i) = *(volatile const uint32_t *)((uint32_t)stock_osd_window_records + i);
    struct state *s = (struct state *)(block + AT_STATE);
    for (uint32_t i = 0; i < sizeof *s / 4u; i++)
        ((volatile uint32_t *)s)[i] = 0;
    s->magic = STATE_MAGIC;
    PAGE1.windows = (const struct stock_zui_window *)block;
    return s;
}

#endif

/* hdr_tone keeps its setting through these (see its source). */
static const uint32_t no_byte = 0;
static volatile uint8_t *tone_byte(uint32_t which) {
    struct state *s = state_get();
    if (!s)
        return (volatile uint8_t *)&no_byte; /* read only: every writer has ensured the block first */
    return which ? &s->advertised : &s->tone;
}
#define CHOICE (*tone_byte(0))
#define ADVERTISED (*tone_byte(1))
#define TONE_STATE_READY() (state_ensure() != 0)
#include "../hdr_tone/hdr_tone.c"

/* ---- stock routines by run-time address -------------------------------------------------------------------------- */

#ifndef FW_FLASH_READ /* a host test has its own */
#define FW_FLASH_READ ((uint32_t (*)(uint32_t, uint32_t, void *))0x2a3b24u) /* offset, length, destination */
#endif
#define FW_BRACKET ((void (*)(uint32_t))0x208529u)
#define FW_MATRIX ((void (*)(uint32_t, const int16_t *))0x2b3232u)
#define FW_FINAL ((void (*)(uint32_t, const uint8_t *const *))0x23e703u)
#define FW_GAIN2 ((void (*)(uint32_t, uint32_t))0x2b3432u)
#define FW_GAIN_CODE ((uint32_t (*)(uint32_t))0x2640e2u)
#define FW_SET_GAIN ((void (*)(uint32_t, uint32_t))0x2b3d95u)
#define FW_STORED_CONTRAST ((uint32_t (*)(void))0x267386u)
#define HDR_ACTIVE (*(volatile const uint8_t *)0x473650)

#define PROFILE_FLASH 0xa30000u /* above 8 MiB: blank on the unit, not read by stock */
#define DEFAULT_CONTRAST 75u
#define ZONE_FULL 0xff00u
#define ZONES 384u

/* ---- the flash block ---------------------------------------------------------------------------------------------- */

static uint32_t crc32(const uint8_t *p, uint32_t n) {
    uint32_t c = 0xffffffffu;
    while (n--) {
        c ^= *p++;
        for (uint32_t k = 0; k < 8; k++)
            c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1u)));
    }
    return ~c;
}

/* What a choice may hold, wherever it came from: used on the flash block and, in firmware/livecal, on format 2. */
#define PROFILE_IN_RANGE(p)                                                                                          \
    if ((p)->contrast > 100 || (p)->blend > 256 || ((p)->peak && ((p)->peak < MIN_PEAK || (p)->peak > UNKNOWN_NITS))) \
        return 0;                                                                                                    \
    for (uint32_t k = 0; k < 9; k++)                                                                                 \
        if ((p)->matrix[k] > 4095 || (p)->matrix[k] < -4095)                                                         \
            return 0;

#ifndef MODES_DATA_EXTERNAL
static uint32_t block_good(const struct profile_block *b) {
    if (b->magic[0] != 'H' || b->magic[1] != 'D' || b->magic[2] != 'R' || b->magic[3] != 'P' || b->version != 1 ||
        b->length != sizeof *b || b->crc != crc32((const uint8_t *)b->choice, sizeof b->choice))
        return 0;
    for (uint32_t i = 0; i < 2; i++) {
        const struct profile *p = &b->choice[i];
        PROFILE_IN_RANGE(p)
    }
    return 1;
}
#endif

/* An including build (firmware/menu) may have more choices than the two the flash block holds. */
#ifndef MODE_LAST
#define MODE_LAST MODE_REFERENCE
#define PROFILE_INDEX(mode) ((mode) - 1u)   /* the block's entry for a choice; 2 or more: none */
#define MODE_SETTING_OK(mode) normal_set()  /* the stock Smart HDR setting a choice sits on */
#define MODES_LOADED() ((void)0)            /* after the flash block was read */
#endif

#ifdef MODES_DATA_EXTERNAL
static const struct profile *profile_of(const struct state *s, uint32_t mode);
#else
static const struct profile *profile_of(const struct state *s, uint32_t mode) {
    return s->loaded && PROFILE_INDEX(mode) < 2u ? &s->data.choice[PROFILE_INDEX(mode)] : 0;
}
#endif

/* ---- the choice ---------------------------------------------------------------------------------------------------- */

static uint32_t normal_set(void) { return (SETTINGS[S_SMART_HDR] & 0x90u) == 0x80u; }

uint32_t modes_selected(void) {
    const struct state *s = state_get();
    return s && s->mode && MODE_SETTING_OK(s->mode) ? s->mode : MODE_STOCK;
}

static uint32_t modes_on_screen(void) { return HDR_ACTIVE == 1 ? modes_selected() : MODE_STOCK; }

void modes_select(uint32_t mode) {
    struct state *s = state_get();
    if (mode > MODE_LAST || (!s && !mode))
        return;
    if (!s)
        s = state_ensure();
    if (!s || mode == s->mode)
        return;
    if (mode) { /* read at every selection, so a rewritten block is picked up */
#ifndef MODES_DATA_EXTERNAL
        FW_FLASH_READ(PROFILE_FLASH, sizeof s->data, &s->data);
        s->loaded = block_good(&s->data);
#endif
        MODES_LOADED();
    }
    s->mode = (uint8_t)mode;
    REAPPLY = 1; /* stock then loads Normal again, tables and records, on its next HDR pass */
}

/* ---- contrast: the path stock takes before it enters HDR (0x23e97d), not the dimmer one of a write during HDR ----- */

static void contrast_apply(uint32_t contrast) {
    FW_GAIN2(0, 0);
    FW_SET_GAIN(0, FW_GAIN_CODE(contrast) & 0xffu);
}

static uint32_t wanted_contrast(const struct state *s, uint32_t mode) {
    const struct profile *p = profile_of(s, mode);
    return p ? p->contrast : DEFAULT_CONTRAST;
}

void orig_fn_23e921(uint32_t window, uint32_t contrast);

/* Around the stock contrast apply. While a choice is on screen the user's value does not reach the hardware. */
void modes_contrast(uint32_t window, uint32_t contrast) {
    struct state *s = state_get();
    const uint32_t mode = modes_on_screen();
    if (s && HDR_ACTIVE != 1)
        s->pinned = 0; /* left HDR: the preset applies the user's value */
    if (mode && s->pinned)
        contrast_apply(wanted_contrast(s, mode));
    else
        orig_fn_23e921(window, contrast);
}

/* Before the stock HDR enter / leave: leaving re-applies the preset, which must get the user's contrast. */
void modes_hdr_switch(uint32_t unused, uint32_t enter) {
    (void)unused;
    struct state *s = state_get();
    if (s && !(enter & 0xffu))
        s->pinned = 0;
}

/* ---- after stock's loader of HDR Normal (backlight curve, matrix record 5, table record 0x17) ----------------------- */

void orig_fn_20877a(uint32_t record);

void modes_load_normal(uint32_t record) {
    orig_fn_20877a(record);
    struct state *s = state_get();
    if (!s)
        return;
    const uint32_t mode = modes_selected();
    if (!mode) {
        if (s->pinned) { /* switched off on screen: give the contrast back */
            s->pinned = 0;
            contrast_apply(FW_STORED_CONTRAST());
        }
        return;
    }
    contrast_apply(wanted_contrast(s, mode));
    s->pinned = 1;
    const struct profile *p = profile_of(s, mode);
    if (!p || !(p->flags & (HAS_MATRIX | HAS_TABLE)))
        return;
    const uint32_t window = SETTINGS[0xc57];
    FW_BRACKET(0); /* as stock brackets its own writes of these two */
    if (p->flags & HAS_MATRIX)
        FW_MATRIX(window, p->matrix);
    if (p->flags & HAS_TABLE) {
        const uint8_t *channels[3] = {p->table, p->table + 320, p->table + 640};
        FW_FINAL(window, channels);
    }
    FW_BRACKET(1);
}

/* ---- tone ----------------------------------------------------------------------------------------------------------- */

void modes_build_lut(uint32_t *lut) {
    const uint32_t mode = modes_selected();
    if (mode && EOTF_APPLIED == 2 && !CLIP_ON) {
        const struct profile *p = profile_of(state_get(), mode);
        const uint32_t peak = p ? p->peak : 0, source = source_peak(APPLIED_MASTER, APPLIED_MAXCLL);
        if (peak && source > peak) { /* full scale stays 10000 nit, as Normal's table has it */
            eetf_build(lut, pq_position(source), pq_position(peak), FULL);
            return;
        }
    }
    tone_build_lut(lut);
}

/* ---- backlight: after stock has turned the statistics into one target per zone -------------------------------------- */

#ifndef FW_BLOCKS_TO_ZONES /* an including build may put another zone routine in front of stock's */
#define FW_BLOCKS_TO_ZONES ((void (*)(const uint8_t *, uint16_t *))0x2dd042u)
#endif

void modes_calibrated_zones(const uint8_t *blocks, uint16_t *zones);

/* `blocks`: two bytes per zone, block average then block maximum. Runs in the interrupt; reads only. */
void modes_blocks_to_zones(const uint8_t *blocks, uint16_t *zones) {
    FW_BLOCKS_TO_ZONES(blocks, zones);
    const uint32_t mode = modes_on_screen();
    if (!mode)
        return;
    if (mode == MODE_REFERENCE) {
        for (uint32_t z = 0; z < ZONES; z++)
            zones[z] = ZONE_FULL;
        return;
    }
    modes_calibrated_zones(blocks, zones);
}

/* Calibrated: a zone aims between the block average and maximum. */
void modes_calibrated_zones(const uint8_t *blocks, uint16_t *zones) {
    const struct profile *p = profile_of(state_get(), MODE_CALIBRATED);
    const uint32_t blend = p ? p->blend : 0;
    if (!blend)
        return;
    for (uint32_t z = 0; z < ZONES; z++) {
        const uint32_t average = blocks[2 * z], peak = blocks[2 * z + 1];
        if (peak <= average)
            continue;
        const uint32_t aim = (average << 8) + (peak - average) * blend; /* at most peak << 8 */
        if (aim > zones[z])
            zones[z] = (uint16_t)aim;
    }
}

/* ---- DDC/CI: VCP E7 -------------------------------------------------------------------------------------------------- */

#define VCP_HDR_MODE 0xe7u

/* In place of the stock parser call; hdr_tone's dispatcher (VCP EF) runs inside it. */
uint32_t modes_ddc_dispatch(uint32_t port) {
    volatile uint8_t *f = (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    const uint32_t length = f[0] & 0x7fu, type = f[1], code = f[2];
    const uint32_t value = ((uint32_t)f[3] << 8) | f[4];
    const uint32_t result = tone_ddc_dispatch(port);
    if (code != VCP_HDR_MODE)
        return result;
    if (type == 0x03 && length >= 4u) {
        modes_select(value);
    } else if (type == 0x01 && length >= 2u && f[1] == 0x02 && f[3] == VCP_HDR_MODE) { /* a Get VCP reply was built */
        const struct state *s = state_get();
        f[2] = 0; /* supported */
        f[4] = 0;
        f[5] = 0;
        f[6] = MODE_LAST;
        f[7] = s && s->mode && s->loaded; /* current value, high byte: 1 = the flash block is in use */
        f[8] = s ? s->mode : 0;
    }
    return result;
}
