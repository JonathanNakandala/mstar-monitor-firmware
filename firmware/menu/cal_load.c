/* The calibration block: read a piece per main loop pass, checked, and expanded into the table the stock download
 * takes. Any failed check leaves nothing to apply; the other copy is tried first. Also the built-in wrong tables. */
#include "cal_load.h"
#ifdef LIVECAL
#include "../livecal/cube.h"
#include "../livecal/live.h"
#endif

#define FW_FLASH_READ ((uint32_t (*)(uint32_t, uint32_t, void *))0x2a3b24u) /* offset, length, destination */
#define IDENTITY ((const uint32_t *)0x004007d8u) /* stock's identity table, as its download takes it */
#define CHUNK 1024u
#define UNIT_CHUNK 32u /* the EEPROM is slow: a piece per pass keeps the keys answering */
#define LUMA_FLOOR 4096u /* 16 << 8 */
#define LUMA_SPAN (219u * 256u)

enum { L_IDLE, L_HEADERS, L_BODY, L_UNIT, L_EXPAND, L_DONE };

struct cal_table cal_table_state;
static struct cal_header head[2];
static uint8_t *bytes; /* the raw cube: the second half of the table, expanded in place */
static uint32_t stage, order[2], tries, at, crc, unit_crc, unit_at, unit_known, failure;

static uint32_t flash_of(uint32_t copy) { return (copy ? CAL_COPY_B : CAL_COPY_A) + CAL_OFFSET; }

static void fill(uint8_t *to, uint32_t n) {
    for (uint32_t i = 0; i < n; i++)
        to[i] = 0x5a; /* a short read cannot leave an old good copy */
}

static uint32_t allocate(void) {
    if (!cal_table_state.words)
        cal_table_state.words = (uint32_t *)stock_heap_alloc(CAL_TABLE_BYTES);
    return cal_table_state.words != 0;
}

void cal_load_stop(void) {
    cal_table_state.holds = HOLDS_NOTHING;
    cal_table_state.reason = R_OFF;
    stage = L_IDLE;
}

void cal_load_block(void) {
    cal_table_state.holds = HOLDS_NOTHING;
    if (!allocate()) {
        cal_table_state.reason = R_NO_MEMORY;
        stage = L_DONE;
        return;
    }
    bytes = (uint8_t *)cal_table_state.words + CAL_CUBE_BYTES;
    cal_table_state.reason = R_LOADING;
    stage = L_HEADERS;
}

uint32_t cal_loading(void) { return stage != L_IDLE && stage != L_DONE; }

static uint32_t header_fault(const struct cal_header *h) {
    if (h->magic != CAL_MAGIC)
        return R_NO_BLOCK;
    if (h->version != CAL_VERSION || h->header_bytes != CAL_HEADER || h->sections != 1 ||
        h->section[0].type != CAL_SECTION_CUBE || h->section[0].bytes != CAL_CUBE_BYTES ||
        h->body_bytes != CAL_CUBE_BYTES || h->mode != 0)
        return R_VERSION;
    return h->app_id == CAL_APP_ID ? R_OFF : R_APP;
}

static uint32_t header_crc(const struct cal_header *h) {
    const uint8_t *p = (const uint8_t *)h;
    return cal_crc32(cal_crc32(~0u, p, 16), p + 20, CAL_HEADER - 20u);
}

/* The next copy in order that has a usable header; none left: the end, with the first fault seen. */
static void next_copy(uint32_t fault) {
    if (fault != R_OFF && (failure == R_OFF || failure == R_NO_BLOCK))
        failure = fault;
    while (tries < 2) {
        const struct cal_header *h = &head[order[tries]];
        const uint32_t bad = header_fault(h);
        if (bad == R_OFF) {
            at = 0;
            crc = header_crc(h);
            fill(bytes, CAL_CUBE_BYTES);
            stage = L_BODY;
            return;
        }
        if (failure == R_OFF || failure == R_NO_BLOCK)
            failure = bad;
        tries++;
    }
    cal_table_state.reason = failure;
    stage = L_DONE;
}

static void read_headers(void) {
    for (uint32_t copy = 0; copy < 2; copy++) {
        fill((uint8_t *)&head[copy], CAL_HEADER);
        FW_FLASH_READ(flash_of(copy), CAL_HEADER, &head[copy]);
    }
    const uint32_t b_first = header_fault(&head[1]) == R_OFF &&
                             (header_fault(&head[0]) != R_OFF || (int32_t)(head[1].sequence - head[0].sequence) > 0);
    order[0] = b_first;
    order[1] = !b_first;
    tries = 0;
    failure = R_OFF;
    next_copy(R_OFF);
}

static void read_body(void) {
    const uint32_t n = CAL_CUBE_BYTES - at < CHUNK ? CAL_CUBE_BYTES - at : CHUNK;
    FW_FLASH_READ(flash_of(order[tries]) + CAL_HEADER + at, n, bytes + at);
    crc = cal_crc32(crc, bytes + at, n);
    at += n;
    if (at < CAL_CUBE_BYTES)
        return;
    if (~crc != head[order[tries]].crc) {
        tries++;
        next_copy(R_DAMAGED);
        return;
    }
    if (!unit_known) { /* once per start */
        unit_at = 0;
        unit_crc = ~0u;
    }
    stage = L_UNIT;
}

/* The block must come from this monitor. */
static void read_unit(void) {
    uint8_t piece[UNIT_CHUNK];
    if (!unit_known) {
        const uint32_t n = CAL_FACTORY_BYTES - unit_at < UNIT_CHUNK ? CAL_FACTORY_BYTES - unit_at : UNIT_CHUNK;
        fw_eeprom_read(CAL_FACTORY_AT + unit_at, piece, n);
        unit_crc = cal_crc32(unit_crc, piece, n);
        unit_at += n;
        if (unit_at < CAL_FACTORY_BYTES)
            return;
        unit_known = 1;
    }
    if (~unit_crc != head[order[tries]].unit) {
        tries++;
        next_copy(R_UNIT);
        return;
    }
    stage = L_EXPAND;
}

/* Every word near stock's identity, padding exactly zero: a wrong file cannot black out the picture or the menu. */
static void expand(void) {
    const uint16_t *cube = (const uint16_t *)bytes;
    uint32_t *out = cal_table_state.words;
    for (uint32_t i = 0; i < CAL_POINTS * 3u; i++) {
        const uint32_t value = cube[i], same = IDENTITY[i];
        const uint32_t off = value > same ? value - same : same - value;
        if (off > (same ? CAL_LIMIT : 0u)) {
            tries++;
            next_copy(R_TOO_FAR);
            return;
        }
        out[i] = value; /* 4 i never passes the 2 i still to be read in the upper half */
    }
    cal_table_state.header = &head[order[tries]];
    cal_table_state.holds = HOLDS_BLOCK;
    cal_table_state.reason = R_OFF;
    stage = L_DONE;
}

void cal_load_step(void) {
    if (stage == L_HEADERS)
        read_headers();
    else if (stage == L_BODY)
        read_body();
    else if (stage == L_UNIT)
        read_unit();
    else if (stage == L_EXPAND)
        expand();
}

/* The four wrong tables. 0: first axis x 0.8. 1, 2: the second, the third axis x 0.8 about the middle. 3: a step down at grid
 * level 8 of the first axis. livecal/calblock.py builds the same tables. */
void cal_load_test(uint32_t test) {
    cal_table_state.holds = HOLDS_NOTHING;
    stage = L_IDLE;
    if (!allocate()) {
        cal_table_state.reason = R_NO_MEMORY;
        return;
    }
    for (uint32_t p = 0; p < CAL_POINTS; p++) {
        uint32_t w[3] = {IDENTITY[3 * p], IDENTITY[3 * p + 1], IDENTITY[3 * p + 2]};
        if (w[0]) {
            if (test == 0)
                w[0] = w[0] * 4u / 5u;
            else if (test < 3)
                w[test] = (uint32_t)(0x8000 + ((int32_t)w[test] - 0x8000) * 4 / 5);
            else if (((w[0] - LUMA_FLOOR) * 16u + LUMA_SPAN / 2u) / LUMA_SPAN >= 8u)
                w[0] -= 0x1000u;
        }
        for (uint32_t c = 0; c < 3; c++)
            cal_table_state.words[3 * p + c] = w[c];
    }
    cal_table_state.holds = HOLDS_TEST + test;
    cal_table_state.reason = R_OFF;
}

#ifdef LIVECAL
/* The table received over DDC/CI (livecal/cube.c), already checked there. */
static void load_from(uint32_t holds, void (*expand_into)(uint32_t *)) {
    cal_table_state.holds = HOLDS_NOTHING;
    stage = L_IDLE;
    if (!allocate()) {
        cal_table_state.reason = R_NO_MEMORY;
        return;
    }
    expand_into(cal_table_state.words);
    cal_table_state.holds = holds;
    cal_table_state.reason = R_OFF;
}

void cal_load_sent(uint32_t holds) { load_from(holds, cube_expand); }
/* The table of this mode, stored with the data or sent with it (livecal/keep.c). */
static void expand_stored(uint32_t *words) { store_table_expand(hdr_mode(), words); }
void cal_load_stored(uint32_t holds) { load_from(holds, expand_stored); }
#endif
