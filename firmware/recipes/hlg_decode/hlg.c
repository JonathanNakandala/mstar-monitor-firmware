/* HLG input: load an HLG decode curve into the live HDR pipeline's linearisation LUT instead of PQ. Dell
 * UP2718Q; tried in the emulator only.
 *
 * Two stock functions are wrapped:
 *  - the HDR metadata sanitiser keeps the EOTF byte of an HLG source (stock replaces zero-luminance metadata by a default block
 *    that says PQ) and always takes the luminance fields of the 1000 nit default, the HLG reference display the curve is made
 *    for. The primaries are left as stock would have them;
 *  - the 513-point PQ LUT builder builds the HLG curve when the metadata being applied says HLG, and is stock otherwise.
 *
 * LUT entry = 0.1 * inverse_OETF(signal) ^ 1.2 of the builder's full scale (10000 nit), at the stock builder's input positions.
 * The 1.2 is per channel: greys follow BT.2100, saturated colours do not (BT.2100 applies the gamma to luminance).
 */
#include "stock_up2718q.h"

/* byte 3 (EOTF) of the metadata record the HDR apply function copied before it builds the LUTs */
#define EOTF_APPLIED (*(volatile const uint8_t *)0x4736cb)
#define EOTF_HLG 3
#define SEG_END ((const uint32_t *)0x36d5f4)   /* stock input positions: 17 segment ends */
#define SEG_COUNT ((const uint32_t *)0x36d638) /* 16 point counts, 512 in all */
#define HLG_INV ((const uint32_t *)0x40f2d8)   /* stock inverse OETF, x = i/512, scale 2^32; word 512 = last step */
#define CLIP_ON (*(volatile const uint8_t *)0x4006b0)
#define CLIP_NITS (*(volatile const uint16_t *)0x4006b2)
#define NORM_NITS (*(volatile const uint16_t *)0x4006b4)
#define FULL 0xfff00000u    /* LUT value of 10000 nit */
#define TENTH 429391872u    /* FULL / 10: LUT value of 1000 nit */
#define X_FULL 0xff00u      /* input position of signal 1.0 */

typedef uint32_t (*pow16_fn)(uint32_t x_q16, uint32_t exponent_q12);
typedef uint32_t (*eotf_fn)(uint32_t x);
typedef uint32_t (*nits_fn)(uint32_t nits, uint32_t zero);
#define STOCK_POW16 ((pow16_fn)0x2bb165)
#define STOCK_PQ_EOTF ((eotf_fn)0x2b66f5)
#define STOCK_PQ_CODE ((nits_fn)0x2b6c1b) /* nits to 10-bit PQ code, as the stock builder calls it */

uint32_t orig_hdr_metadata_sanitise(uint8_t *record);
void orig_pq_st2084_lut513_build(uint32_t *lut);

uint32_t hlg_sanitise(uint8_t *record) {
    if (record[3] != EOTF_HLG)
        return orig_hdr_metadata_sanitise(record);
    /* Stock first: it keeps the source's primaries when the luminance fields are usable and writes its whole default block when
     * they are not, so the gamut matrix is what stock HLG gets. Then only the luminance fields and the EOTF are ours. */
    orig_hdr_metadata_sanitise(record);
    uint16_t *lum = (uint16_t *)(record + 0x16); /* the values of the stock default block (0x2b4c49) */
    lum[0] = 1000;  /* max mastering luminance, nit */
    lum[1] = 0;
    lum[2] = 10000;
    lum[3] = 0;
    record[3] = EOTF_HLG;
    record[5] = 0; /* padding; stock can leave a stack byte here and the change test compares it */
    return 1;
}

static uint64_t inverse_oetf_point(uint32_t i) {
    return i < 512 ? (uint64_t)HLG_INV[i] : (uint64_t)HLG_INV[511] + HLG_INV[512];
}

/* LUT value for one input position */
static uint32_t hlg_value(uint32_t x) {
    uint32_t q = (x * 65536u / 255u) << 1; /* x * 512 / 0xff00 in Q16 */
    uint32_t i = q >> 16, f = q & 0xffff;
    uint64_t a = inverse_oetf_point(i);
    if (f)
        a += (inverse_oetf_point(i + 1) - a) * f >> 16;
    uint32_t e = a >= (1ull << 32) ? 0x80000000u : (uint32_t)(a >> 1); /* Q31, at most 1.0 */
    if (!e)
        return 0;
    /* e^1.2 = e * e^0.2. Scale e by 32^k into the top of the range first: the stock power helper has 16 bits, and
     * (32^k)^0.2 = 2^k is a shift. */
    uint32_t t = e, k = 0;
    while (t < (1u << 26)) {
        t <<= 5;
        k++;
    }
    uint32_t x16 = t >> 15;
    uint32_t g = STOCK_POW16(x16 > 0xffff ? 0xffff : x16, 819); /* 819/4096 = 0.19995 */
    uint32_t v = (uint32_t)((uint64_t)e * g >> (16 + k));
    return (uint32_t)((uint64_t)v * TENTH >> 31);
}

void hlg_build_lut(uint32_t *lut) {
    if (EOTF_APPLIED != EOTF_HLG) {
        orig_pq_st2084_lut513_build(lut);
        return;
    }
    /* the same peak clip and normalisation as the stock builder applies to PQ */
    uint32_t limit = 0xffffffffu, norm = 0;
    if (CLIP_ON) {
        limit = STOCK_PQ_EOTF(STOCK_PQ_CODE(CLIP_NITS, 0) * X_FULL / 0x3ff);
        norm = STOCK_PQ_EOTF(STOCK_PQ_CODE(NORM_NITS, 0) * X_FULL / 0x3ff);
    }
    uint32_t pos = 0, n = 0;
    for (uint32_t s = 0; s < 16; s++) {
        uint32_t count = SEG_COUNT[s];
        uint32_t step = (SEG_END[s + 1] - SEG_END[s] + (count >> 1)) / count;
        for (uint32_t j = 0; j < count; j++, pos += step) {
            uint32_t v = hlg_value(pos < X_FULL ? pos : X_FULL);
            if (v > limit)
                v = limit;
            if (norm) {
                uint64_t w = (uint64_t)v * FULL / norm;
                v = w >= 0xffff0000u ? 0xffff0000u : (uint32_t)w;
            }
            lut[n++] = v;
        }
    }
    lut[n] = lut[n - 1] - lut[n - 2];
}
