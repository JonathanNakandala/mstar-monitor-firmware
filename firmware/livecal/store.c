/* Calibration data, format 2: its layout, its checks, and the two RAM copies. Included by menu/curves.c in the live build, in
 * place of the format 1 reader; format2.py writes the same layout.
 *
 * One of the two RAM copies is in force, the other is scratch. Data from flash and data from a message go into scratch,
 * pass good(), and only then change places with the copy in force: a bad block of either kind changes nothing.
 *
 * In flash: a 64 KB block at 0xa30000 and one at 0xa40000; the good one with the higher sequence is used. Format 1
 * ("HDRP") is not read here, and format 2 ("HDR2") is not read by the plain menu: each ignores the other's magic.
 * Header bytes 32..37 hold two bytes for each entry: the test switches (LS_* of live.h) and the strength (35..50 with
 * LS_STRENGTH, else 0). Blocks written before them have 0 there: no switches.
 *
 * Room in each 64 KB block (header word `sdr_at` must be 0):
 *     +0x0000  this block (3,696 bytes, one 4 KB sector)
 *     +0x2000  SDR tables, up to 8 KB; not read by this version
 *     +0x4000  3D table of Reference, only with bit 0 of `cubes`: 4,944 points of three 12-bit offsets = 22,248 bytes
 *     +0x9800  3D table of Reference zoned, only with bit 1
 * For each table the header names the CRC-32 of its packed bytes, and the application and unit both were made for;
 * keep.c reads them. */
#include "cube.h"
#include "devload.h"
#include "live.h"

struct lc_entry {
    struct profile profile; /* Pleasing: matrix and table only; contrast, blend and peak are 0 */
    struct mode_curve curve;
};
struct lc_block {
    uint8_t magic[4]; /* "HDR2" */
    uint16_t version, header_bytes;
    uint32_t length, crc; /* crc: of every byte after this field */
    uint32_t sequence;
    uint8_t start_mode, has_looks, zero[2];
    uint32_t sdr_at, cubes; /* bit e: entry e (Reference, zoned) has a 3D table */
    struct lc_switches switches[LC_ENTRIES]; /* the test switches that belong to each entry; all 0: none */
    uint8_t zero_too[2];
    uint32_t cube_crc[LC_TABLES], cube_app, cube_unit; /* 0 without a table */
    uint32_t reserved[2];
    struct lc_entry entry[LC_ENTRIES];
    uint16_t look[2][CURVE_POINTS]; /* Natural, Lively; only with has_looks */
};
_Static_assert(sizeof(struct lc_entry) == 1124 && sizeof(struct lc_block) == LC_BYTES, "layout written by format2.py");
#define CRC_FROM 16u /* the first byte the CRC covers */

static uint32_t switches_good(const struct lc_switches *s) {
    if (s->on & ~LS_ALL)
        return 0;
    return (s->on & LS_STRENGTH) ? s->strength >= LS_LEAST && s->strength <= LS_MOST : !s->strength;
}

static struct lc_block block[2];
static uint32_t in_force, source; /* index of the copy in force; LC_* */
#define ACTIVE (&block[in_force])
#define SCRATCH (&block[in_force ^ 1u])

static uint32_t entry_good(const struct lc_entry *e, uint32_t pleasing) {
    PROFILE_IN_RANGE(&e->profile)
    if ((e->profile.flags & ~(HAS_MATRIX | HAS_TABLE)) || (e->curve.flags & ~HAS_CURVE) || e->profile.blend)
        return 0;
    if (pleasing && (e->profile.contrast || e->profile.peak || e->curve.clip_nits))
        return 0; /* stock Vivid's own: a value here would say something this build does not do */
    return CURVE_IN_RANGE(&e->curve);
}

static uint32_t good(const struct lc_block *b) {
    static const uint8_t magic[4] = {'H', 'D', 'R', '2'};
    uint32_t wrong = b->version != LC_VERSION || b->header_bytes != LC_HEADER || b->length != sizeof *b ||
                     b->start_mode > HDR_PLEASING || b->start_mode == HDR_CALIBRATED || b->has_looks > 1u ||
                     b->zero[0] || b->zero[1] || b->sdr_at || b->zero_too[0] || b->zero_too[1] ||
                     b->cubes >= 1u << LC_TABLES || (!b->cubes && (b->cube_app || b->cube_unit));
    for (uint32_t i = 0; i < LC_TABLES; i++)
        wrong |= !(b->cubes >> i & 1u) && b->cube_crc[i];
    for (uint32_t i = 0; i < 4; i++)
        wrong |= b->magic[i] != magic[i];
    for (uint32_t i = 0; i < 2; i++)
        wrong |= b->reserved[i];
    for (uint32_t i = 0; i < LC_ENTRIES; i++)
        wrong |= !switches_good(&b->switches[i]);
    if (wrong || b->crc != crc32((const uint8_t *)b + CRC_FROM, sizeof *b - CRC_FROM))
        return 0;
    for (uint32_t i = 0; i < LC_ENTRIES; i++)
        if (!entry_good(&b->entry[i], i == LC_ENTRIES - 1u))
            return 0;
    return !b->has_looks || (rising(b->look[0]) && rising(b->look[1]));
}

static void swap(uint32_t from) {
    in_force ^= 1u;
    source = from;
}

#include "keep.c"

/* The defaults of format2.py: no matrix, table or curve anywhere, contrast 75 in the two Reference entries. */
uint32_t store_begin(uint32_t base) {
    struct lc_block *const s = SCRATCH;
    if (base > LC_BASE_ACTIVE || (base == LC_BASE_ACTIVE && !source))
        return 0;
    for (uint32_t i = 0; i < sizeof *s / 4u; i++)
        ((uint32_t *)s)[i] = base ? ((const uint32_t *)ACTIVE)[i] : 0;
    if (base)
        return 1;
    s->magic[0] = 'H';
    s->magic[1] = 'D';
    s->magic[2] = 'R';
    s->magic[3] = '2';
    s->version = LC_VERSION;
    s->header_bytes = LC_HEADER;
    s->length = sizeof *s;
    s->entry[0].profile.contrast = s->entry[1].profile.contrast = DEFAULT_CONTRAST;
    return 1;
}

void store_write(uint32_t offset, const uint8_t *from, uint32_t count) {
    for (uint32_t i = 0; i < count && offset + i < sizeof *SCRATCH; i++)
        ((uint8_t *)SCRATCH)[offset + i] = from[i];
}

uint32_t store_commit(uint32_t crc) {
    SCRATCH->crc = crc;
    if (!good(SCRATCH) || (SCRATCH->cubes && SCRATCH->cube_app != CAL_APP_ID))
        return LC_COMMIT_BAD;
    if (!keep_named())
        return LC_COMMIT_NO_TABLE;
    swap(LC_LIVE);
    return LC_COMMIT_OK;
}

struct lc_switches store_switches(uint32_t mode) {
    static const struct lc_switches none = {0, 0};
    return source && mode >= HDR_REFERENCE && mode <= HDR_PLEASING ? ACTIVE->switches[mode - HDR_REFERENCE] : none;
}

uint32_t store_source(void) { return source; }
uint32_t store_crc(void) { return source ? ACTIVE->crc : 0; }
uint32_t store_start_mode(void) { return source ? ACTIVE->start_mode : HDR_STOCK; }

/* ---- what the recipe and curves.c ask for ---------------------------------------------------------------------------- */

/* Calibrated has no entry: the factory's own matrix and table, contrast 75, as the plain menu does without a block. */
static const struct lc_entry *entry_of(uint32_t mode) {
    return source && mode >= HDR_REFERENCE && mode <= HDR_PLEASING ? &ACTIVE->entry[mode - HDR_REFERENCE] : 0;
}

static const struct profile *profile_of(const struct state *s, uint32_t mode) {
    (void)s;
    const struct lc_entry *const e = entry_of(mode);
    return e ? &e->profile : 0;
}

static const struct mode_curve *curve_of(uint32_t mode) {
    const struct lc_entry *const e = entry_of(mode);
    return e ? &e->curve : 0;
}
#define CURVE_OF(mode) curve_of(mode)
#define LOOKS_STORED (source && ACTIVE->has_looks)
#define LOOK_OF(look) ACTIVE->look[look]

static const uint16_t *pleasing_curve(void) {
    const struct mode_curve *const m = curve_of(HDR_PLEASING);
    return m && (m->flags & HAS_CURVE) ? m->curve : 0;
}
#define PLEASING_MEASURED pleasing_curve()
