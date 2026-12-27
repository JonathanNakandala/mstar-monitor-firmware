/* The LUT 0 (PQ decode) builder of the HDR modes, and the block's curve extension. Included by hdr.c, whose translation
 * unit holds hdr_tone's and hdr_modes' routines.
 *
 * Reference and Calibrated (stock Normal underneath, full scale 10000 nit): an optional measured curve on the PQ signal,
 * then the block's roll-off if it has one, then a hard clip (Reference: 330 cd/m2 without a block). Without any of the
 * three the recipe's builder runs.
 * Pleasing (stock Vivid underneath, full scale 1200 nit as stock): roll-off from the source peak or clip, then the Look
 * curve. A Look never raises a level, so nothing exceeds what stock Vivid does with content up to 1200 nit.
 *
 * NOTHING HERE IS CALIBRATED: without a block the curve is identity, and the Look tables are a grey fit (look_default.h). */
#include "look_default.h"

#define CURVE_POINTS 65u
#define CURVE_STEP (X_FULL / (CURVE_POINTS - 1u))
#define REFERENCE_CLIP 330u
#ifdef LIVECAL /* Reference zoned: its backlight reaches further (measured); the signal's limit only */
#define ZONED_CLIP 850u
#define DEFAULT_CLIP(mode) ((mode) == HDR_ZONED ? ZONED_CLIP : REFERENCE_CLIP)
#else
#define DEFAULT_CLIP(mode) REFERENCE_CLIP
#endif
#define HAS_CURVE 1u

struct mode_curve {
    uint16_t flags, clip_nits; /* clip_nits 0: the mode's default */
    uint16_t curve[CURVE_POINTS], pad;
};
#ifndef MODES_DATA_EXTERNAL
struct curve_block { /* in flash after the "HDRP" block (livecal/format1.py) */
    uint8_t magic[4]; /* "HDRX" */
    uint16_t version, length;
    uint32_t crc; /* of the bytes after this field */
    struct mode_curve mode[2]; /* Calibrated, Reference (both Reference modes) */
    uint16_t look[2][CURVE_POINTS]; /* Natural, Lively; Vivid is stock */
};
_Static_assert(sizeof(struct mode_curve) == 136 && sizeof(struct curve_block) == 544, "layout read by format1.py");

static struct curve_block extra;
static uint32_t extra_good;
#define CURVE_OF(mode) (extra_good ? &extra.mode[PROFILE_INDEX(mode)] : 0)
#define LOOKS_STORED extra_good
#define LOOK_OF(look) extra.look[look]
#endif

static uint32_t rising(const uint16_t *t) {
    for (uint32_t i = 0; i < CURVE_POINTS; i++)
        if (t[i] > X_FULL || (i && t[i] < t[i - 1]))
            return 0;
    return 1;
}

#define CURVE_IN_RANGE(m)                                                                    \
    ((!(m)->clip_nits || ((m)->clip_nits >= MIN_PEAK && (m)->clip_nits <= UNKNOWN_NITS)) && \
     (!((m)->flags & HAS_CURVE) || rising((m)->curve)))

#ifdef MODES_DATA_EXTERNAL
#include "../livecal/store.c"
#else
static void tables_loaded(void) {
    FW_FLASH_READ(PROFILE_FLASH + sizeof(struct profile_block), sizeof extra, &extra);
    extra_good = extra.magic[0] == 'H' && extra.magic[1] == 'D' && extra.magic[2] == 'R' && extra.magic[3] == 'X' &&
                 extra.version == 1 && extra.length == sizeof extra &&
                 extra.crc == crc32((const uint8_t *)extra.mode, sizeof extra - 12u) && rising(extra.look[0]) &&
                 rising(extra.look[1]);
    for (uint32_t i = 0; extra_good && i < 2u; i++) {
        const struct mode_curve *m = &extra.mode[i];
        extra_good = CURVE_IN_RANGE(m);
    }
}
#endif

static uint32_t along(const uint16_t *t, uint32_t x) {
    const uint32_t i = x / CURVE_STEP;
    if (i >= CURVE_POINTS - 1u)
        return t[CURVE_POINTS - 1u];
    return t[i] + (uint32_t)(t[i + 1] - t[i]) * (x - i * CURVE_STEP) / CURVE_STEP;
}

struct shape {
    const uint16_t *measured, *look; /* 0: none */
    uint32_t source, target;         /* roll-off from source to target positions; source <= target: none */
    uint32_t clip;                   /* highest position */
};

/* The stock builder's loop, as hdr_tone's eetf_build, with our mapping in front of the PQ decode. */
static void shaped_build(uint32_t *lut, const struct shape *s, uint32_t norm) {
    uint32_t pos = 0, n = 0;
    for (uint32_t segment = 0; segment < 16; segment++) {
        const uint32_t count = SEG_COUNT[segment];
        const uint32_t step = (SEG_END[segment + 1] - SEG_END[segment] + (count >> 1)) / count;
        for (uint32_t j = 0; j < count; j++, pos += step) {
            uint32_t x = pos < X_FULL ? pos : X_FULL;
            if (s->measured)
                x = along(s->measured, x);
            if (s->source > s->target)
                x = eetf(x, s->source, s->target);
            if (x > s->clip)
                x = s->clip;
            if (s->look) {
                const uint32_t y = along(s->look, x);
                if (y < x) /* never brighter, whatever the table says */
                    x = y;
            }
            const uint32_t v = STOCK_PQ_EOTF(x);
            const uint64_t w = (uint64_t)(v > norm ? norm : v) * FULL / norm;
            const uint32_t out = w >= 0xffff0000u ? 0xffff0000u : (uint32_t)w;
            lut[n] = n && out < lut[n - 1] ? lut[n - 1] : out;
            n++;
        }
    }
    lut[n] = lut[n - 1] - lut[n - 2];
}

static const uint16_t *look_table(uint32_t look) {
    if (look == LOOK_VIVID)
        return 0;
    if (LOOKS_STORED)
        return LOOK_OF(look);
    return look == LOOK_NATURAL ? look_natural : look_lively;
}

#ifndef PLEASING_MEASURED
#define PLEASING_MEASURED 0 /* no measured curve for this mode in format 1 */
#endif

static uint16_t raw_master, raw_maxcll; /* what the source sent, before stock's sanitiser replaced it */

static void pleasing_build(uint32_t *lut, uint32_t look) {
    const uint32_t master = raw_master ? raw_master : APPLIED_MASTER, cll = raw_master ? raw_maxcll : APPLIED_MAXCLL;
    const uint32_t target = pq_position(REF_NITS), source = source_peak(master, cll);
    struct shape s = {PLEASING_MEASURED, look_table(look), 0, target, target};
    if ((CHOICE & TONE_MASK) != TONE_CLIP && source > REF_NITS) { /* roll-off is this mode's default */
        s.source = pq_position(source);
        s.clip = X_FULL;
    }
    shaped_build(lut, &s, STOCK_PQ_EOTF(target));
}

/* 1: built here. */
static uint32_t normal_build(uint32_t *lut, uint32_t mode) {
    const struct mode_curve *m = CURVE_OF(mode);
    const uint32_t clip = m && m->clip_nits ? m->clip_nits : mode == MODE_CALIBRATED ? 0 : DEFAULT_CLIP(mode);
    const uint16_t *measured = m && (m->flags & HAS_CURVE) ? m->curve : 0;
    if (!clip && !measured)
        return 0;
    const struct profile *p = profile_of(state_get(), mode);
    const uint32_t peak = p ? p->peak : 0, source = source_peak(APPLIED_MASTER, APPLIED_MAXCLL);
    struct shape s = {measured, 0, 0, X_FULL, clip ? pq_position(clip) : X_FULL};
    if (peak && source > peak) {
        s.source = pq_position(source);
        s.target = pq_position(peak);
    }
    shaped_build(lut, &s, FULL);
    return 1;
}

#ifdef LIVECAL
/* What the menu's "Limit" row says for a Reference mode: the data's limit or the mode's default, and no more than the
 * top of the data's curve reaches. */
uint32_t hdr_limit(uint32_t mode) {
    const struct mode_curve *const m = CURVE_OF(mode);
    uint32_t low = 0, high = m && m->clip_nits ? m->clip_nits : DEFAULT_CLIP(mode);
    if (!m || !(m->flags & HAS_CURVE))
        return high;
    while (low < high) {
        const uint32_t middle = (low + high + 1u) / 2u;
        if (pq_position(middle) <= m->curve[CURVE_POINTS - 1u])
            low = middle;
        else
            high = middle - 1u;
    }
    return low;
}
#endif
