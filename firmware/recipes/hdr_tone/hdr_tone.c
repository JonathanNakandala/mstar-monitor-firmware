/* HDR tone mapping that follows the static metadata, and a selectable HLG decode. Dell UP2718Q; tried in
 * the emulator only.
 *
 * One setting, held in RAM and read and written as VCP code EF (vendor range). It is 0 after every start: stock behaviour.
 *   bits 0..1  HDR10 in Smart HDR Vivid: 0 stock, 1 roll-off (BT.2390), 2 clip
 *   bit 4      HLG: decode as HLG (hlg_decode's curve) and advertise HLG in the DisplayPort EDID
 *
 * Only LUT 0 (the PQ linearisation table) changes. Stock Vivid normalises it to max(mastering peak, 1200 nit), so content
 * tagged 4000 nit comes out 3.3 times darker. Modes 1 and 2 keep the normalisation at 1200 nit, whatever the source says:
 *   clip     PQ up to 1200 nit, clipped above: the stock table for content mastered at 1200 nit or less
 *   roll-off the BT.2390 EETF from the source peak down to 1200 nit, per channel, no black lift
 * Smart HDR Normal ignores the metadata in stock (no clip, 10000 nit) and is left alone. */
#include "../hlg_decode/hlg.c"

/* The stock DDC parser; a build with ddc_new_codes passes -DPARSER=ddc_new_codes_dispatch, which calls it in turn. */
#ifdef PARSER
extern uint32_t PARSER(uint32_t port);
#else
#define PARSER ((uint32_t (*)(uint32_t))0x2781d2u)
#endif

/* An including build (hdr_modes) may keep these two bytes elsewhere; it then defines all three names. */
#ifndef CHOICE
/* Our own RAM, in the 64 KB that patch.toml's reserve_heap (and the fail-safe loader) takes from the stock heap: the gap
 * between the loader's largest module (ends 0x533500) and a menu module's tables (0x533600). (The free stretch of the
 * application the code sits in is write-protected at run time.) Nothing clears it: the bytes count only behind the magic. */
#define STATE_MAGIC_WORD (*(volatile uint32_t *)0x00533540u)
#define STATE_BYTES ((volatile uint8_t *)0x00533544u)
#define STATE_MAGIC 0x48445431u /* "HDT1" */
/* The choice after a start: 0 as built. verify.py changes this byte of a test image. */
__attribute__((used)) const uint8_t tone_default_choice = 0;
static inline __attribute__((always_inline)) void tone_state_init(void) {
    if (STATE_MAGIC_WORD != STATE_MAGIC) {
        STATE_BYTES[0] = *(volatile const uint8_t *)&tone_default_choice;
        STATE_BYTES[1] = 0;
        STATE_MAGIC_WORD = STATE_MAGIC;
    }
}
#define CHOICE (*(tone_state_init(), STATE_BYTES))
#define ADVERTISED (*(tone_state_init(), STATE_BYTES + 1)) /* set once an EDID got the HLG bit from us */
#define TONE_STATE_READY() 1
#endif
#define TONE_MASK 0x03u
#define TONE_ROLLOFF 1u
#define TONE_CLIP 2u
#define HLG_ON 0x10u
#define VCP_HDR_TONE 0xefu
#define VCP_MAX (HLG_ON | TONE_CLIP)

#define REF_NITS 1200u      /* stock Vivid's smallest normalisation (0x27e274) */
#define UNKNOWN_NITS 10000u /* MaxCLL of stock's default block: says nothing */
#define MIN_PEAK 100u
#define APPLIED_MASTER (*(volatile const uint16_t *)0x4736de) /* record being applied, 0x4736c8 + 0x16 */
#define APPLIED_MAXCLL (*(volatile const uint16_t *)0x4736e2) /* + 0x1a */
#define REAPPLY (*(volatile uint8_t *)0x4735e4) /* stock: the next HDR pass rebuilds although the metadata is the same */
#define CLIP_WRITE (*(volatile uint16_t *)0x4006b2)
#define NORM_WRITE (*(volatile uint16_t *)0x4006b4)
#define PORT_BUFFER 0x4878e2u
#define PORT_BUFFER_BYTES 0x40u

/* ---- source peak ------------------------------------------------------------------------------------------------ */

/* MaxCLL where it is plausible (and not above the mastering peak), else the mastering peak, else nothing to roll off. */
static uint32_t source_peak(uint32_t master, uint32_t maxcll) {
    uint32_t master_ok = master >= MIN_PEAK && master <= UNKNOWN_NITS;
    if (maxcll >= MIN_PEAK && maxcll < UNKNOWN_NITS)
        return master_ok && master < maxcll ? master : maxcll;
    return master_ok ? master : REF_NITS;
}

static uint32_t pq_position(uint32_t nits) {
    return STOCK_PQ_CODE(nits, 0) * X_FULL / 0x3ff;
}

/* ---- BT.2390 EETF on PQ signal positions (X_FULL = 1.0), source black 0, target black 0 ------------------------- */

static uint32_t mul16(uint32_t a, uint32_t b) { /* Q16 product; both at most 1.0 */
    return (uint32_t)((uint64_t)a * b >> 16);
}

/* x in 0..X_FULL; source > target, both positions of peaks of 1200 nit or more, so the knee is above 0.6 */
static uint32_t eetf(uint32_t x, uint32_t source, uint32_t target) {
    if (x >= source)
        return target;
    uint32_t e = (x << 16) / source;          /* E1 */
    uint32_t max = (target << 16) / source;   /* maxLum */
    uint32_t ks = max + (max >> 1) - 0x8000u; /* 1.5 maxLum - 0.5 */
    if (e <= ks)
        return x;
    uint32_t t = (uint32_t)(((uint64_t)(e - ks) << 16) / (0x10000u - ks));
    uint32_t t2 = mul16(t, t), t3 = mul16(t2, t);
    /* Hermite basis: 2t3 - 3t2 + 1 and t3 - 2t2 + t are not negative on 0..1; -2t3 + 3t2 is 1 minus the first */
    uint32_t h01 = 3 * t2 - 2 * t3, h00 = 0x10000u - h01;
    uint32_t h10 = t3 + t - 2 * t2;
    uint32_t p = mul16(h00, ks) + mul16(h10, 0x10000u - ks) + mul16(h01, max);
    uint32_t out = (uint32_t)((uint64_t)p * source >> 16);
    return out > target ? target : out;
}

/* The stock builder's loop with the roll-off in front of the PQ decode; `source` and `target` are input positions,
 * `norm` the LUT value that becomes full scale. */
static void eetf_build(uint32_t *lut, uint32_t source, uint32_t target, uint32_t norm) {
    uint32_t pos = 0, n = 0;
    for (uint32_t s = 0; s < 16; s++) {
        uint32_t count = SEG_COUNT[s];
        uint32_t step = (SEG_END[s + 1] - SEG_END[s] + (count >> 1)) / count;
        for (uint32_t j = 0; j < count; j++, pos += step) {
            uint32_t v = STOCK_PQ_EOTF(eetf(pos < X_FULL ? pos : X_FULL, source, target));
            uint64_t w = (uint64_t)(v > norm ? norm : v) * FULL / norm;
            uint32_t out = w >= 0xffff0000u ? 0xffff0000u : (uint32_t)w;
            lut[n] = n && out < lut[n - 1] ? lut[n - 1] : out; /* rounding can dip by one step where the knee ends */
            n++;
        }
    }
    lut[n] = lut[n - 1] - lut[n - 2];
}

/* Vivid's: down to stock's 1200 nit normalisation. */
static void rolloff_build(uint32_t *lut, uint32_t source_nits) {
    uint32_t target = pq_position(REF_NITS);
    eetf_build(lut, pq_position(source_nits), target, STOCK_PQ_EOTF(target));
}

/* ---- the two stock HDR functions --------------------------------------------------------------------------------- */

uint32_t tone_sanitise(uint8_t *record) {
    return CHOICE & HLG_ON ? hlg_sanitise(record) : orig_hdr_metadata_sanitise(record);
}

void tone_build_lut(uint32_t *lut) {
    uint32_t choice = CHOICE, eotf = EOTF_APPLIED, mode = choice & TONE_MASK;
    if (eotf == EOTF_HLG && (choice & HLG_ON)) {
        hlg_build_lut(lut);
        return;
    }
    if (eotf != 2 || !mode || !CLIP_ON) { /* stock: SDR-like EOTFs, choice off, Smart HDR Normal */
        orig_pq_st2084_lut513_build(lut);
        return;
    }
    if (mode == TONE_ROLLOFF) {
        uint32_t source = source_peak(APPLIED_MASTER, APPLIED_MAXCLL);
        if (source > REF_NITS) {
            rolloff_build(lut, source);
            return;
        }
    }
    /* clip, and roll-off with nothing to roll off: the stock builder at 1200 nit, its inputs put back afterwards */
    uint16_t clip = CLIP_WRITE, norm = NORM_WRITE;
    CLIP_WRITE = REF_NITS;
    NORM_WRITE = REF_NITS;
    orig_pq_st2084_lut513_build(lut);
    CLIP_WRITE = clip;
    NORM_WRITE = norm;
}

/* ---- the setting over DDC/CI ------------------------------------------------------------------------------------- */

static void choice_set(uint32_t value) {
    if ((value & ~(TONE_MASK | HLG_ON)) || (value & TONE_MASK) > TONE_CLIP || value == CHOICE || !TONE_STATE_READY())
        return;
    CHOICE = (uint8_t)value;
    REAPPLY = 1;
}

/* Called where the stock handler calls the parser; returns what the parser returned. */
uint32_t tone_ddc_dispatch(uint32_t port) {
    volatile uint8_t *f = (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    uint32_t length = f[0] & 0x7fu, type = f[1], code = f[2];
    uint32_t value = ((uint32_t)f[3] << 8) | f[4];
    uint32_t result = PARSER(port);
    if (code != VCP_HDR_TONE)
        return result;
    if (type == 0x03 && length >= 4u) {
        choice_set(value);
    } else if (type == 0x01 && length >= 2u && f[1] == 0x02 && f[3] == VCP_HDR_TONE) { /* a Get VCP reply was built */
        f[2] = 0; /* supported */
        f[4] = 0;
        f[5] = 0;
        f[6] = VCP_MAX;
        f[7] = 0;
        f[8] = CHOICE;
    }
    return result;
}

/* ---- DisplayPort EDID: the HLG bit of the HDR static metadata block ---------------------------------------------- */

/* Before the stock EDID SRAM loader: sets or (only if we ever set it) clears EOTF bit 3, and repairs the block's sum. */
void tone_edid_load(uint32_t port, uint32_t blocks, uint8_t *edid) {
    (void)port;
    uint32_t want = CHOICE & HLG_ON;
    if (blocks < 2 || (!want && !ADVERTISED))
        return;
    uint8_t *ext = edid + 128;
    if (ext[0] != 0x02)
        return;
    uint32_t end = ext[2] > 127 ? 127 : ext[2];
    for (uint32_t i = 4; i + 2 < end; i += (ext[i] & 0x1fu) + 1) {
        if (ext[i] >> 5 != 7 || (ext[i] & 0x1fu) < 2 || ext[i + 1] != 0x06)
            continue;
        uint8_t now = ext[i + 2], next = want ? (uint8_t)(now | 8u) : (uint8_t)(now & ~8u);
        if (next != now) {
            ext[i + 2] = next;
            ext[127] = (uint8_t)(ext[127] + now - next);
            if (want)
                ADVERTISED = 1;
        }
        return;
    }
}
