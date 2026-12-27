/* The 3D tables stored with the calibration data, and those sent with data by message. Included by store.c.
 *
 * Reference and Reference zoned each have their own table (their highlights differ). A mode only ever gets its own.
 *
 * A flash copy with tables is read in pieces from the main loop, after the block itself: the unit's fingerprint from
 * EEPROM (32 bytes a pass, once a start), then each table (1 KB a pass). Until then no data is in force, so the picture
 * never has a part of it. The newer copy that is whole wins: the block, and the tables it names. If no copy is whole,
 * the newest good block comes into force without tables, and page 4 says why for each copy. Flash is only read.
 *
 * In RAM each entry has two buffers of packed offsets (live.h LC_TABLE_BYTES): the one in force and a spare, which takes a table kept by message.
 * Only a commit that has found every table it names changes places. */
#define KEEP_CHUNK 1024u
#define UNIT_PIECE 32u
extern void *stock_heap_alloc(uint32_t bytes);
extern uint32_t start_flags;

enum { K_IDLE, K_BLOCK, K_UNIT, K_TABLE };

static uint8_t *slot[LC_TABLES][2]; /* LC_TABLE_BYTES each, from the application's allocator, when first needed */
static uint32_t slot_crc[LC_TABLES][2], slot_full[LC_TABLES][2], cur[LC_TABLES], kept_gen;
static uint32_t phase, order[2], copies, next_copy_at, entry_at_now, at, running;
static uint32_t unit_at, unit_running, unit_known, unit_is;
static uint8_t why[2];

static uint32_t copy_at(uint32_t i) { return i ? LC_COPY_B : LC_COPY_A; }

static uint32_t read_copy(uint32_t i) {
    SCRATCH->magic[0] = 0; /* a read that fails leaves no old block behind */
    FW_FLASH_READ(copy_at(i), sizeof *SCRATCH, SCRATCH);
    return good(SCRATCH);
}

static uint8_t *buffer(uint32_t e, uint32_t s) {
    if (!slot[e][s])
        slot[e][s] = (uint8_t *)stock_heap_alloc(LC_TABLE_BYTES);
    return slot[e][s];
}

static uint32_t has(uint32_t e, uint32_t s, uint32_t crc) { return slot_full[e][s] && slot_crc[e][s] == crc; }

/* The block of copy `i` comes into force, as it is on the flash now. */
static void take(uint32_t i) {
    if (read_copy(i))
        swap(LC_FLASH_A + i);
}

static void forget_tables(void) {
    for (uint32_t e = 0; e < LC_TABLES; e++)
        slot_full[e][0] = slot_full[e][1] = 0;
}

void store_flash_load(void) {
    uint32_t found = 0, tables = 0, sequence[2] = {0, 0};
    source = LC_NONE;
    forget_tables();
    phase = K_IDLE;
    for (uint32_t i = 0; i < 2; i++) {
        why[i] = LC_W_NO_BLOCK;
        if (!read_copy(i))
            continue;
        why[i] = LC_W_NOT_READ;
        found |= 1u << i;
        tables |= (uint32_t)(SCRATCH->cubes != 0u) << i;
        sequence[i] = SCRATCH->sequence;
    }
    if (!found)
        return;
    order[0] = found == 3u ? (int32_t)(sequence[1] - sequence[0]) > 0 : found >> 1;
    order[1] = order[0] ^ 1u;
    copies = found == 3u ? 2u : 1u;
    next_copy_at = 0;
    if (tables >> order[0] & 1u)
        phase = K_BLOCK; /* store_step goes on */
    else
        take(order[0]);
}

static void refuse(uint32_t reason) {
    why[order[next_copy_at]] = (uint8_t)reason;
    forget_tables();
    next_copy_at++;
    phase = K_BLOCK;
}

/* The unit's fingerprint, a piece a call; 0: not known yet. */
static uint32_t unit_step(void) {
    if (unit_known)
        return 1;
    uint8_t piece[UNIT_PIECE];
    const uint32_t n = CAL_FACTORY_BYTES - unit_at < UNIT_PIECE ? CAL_FACTORY_BYTES - unit_at : UNIT_PIECE;
    fw_eeprom_read(CAL_FACTORY_AT + unit_at, piece, n);
    unit_running = cal_crc32(unit_at ? unit_running : ~0u, piece, n);
    unit_at += n;
    if (unit_at < CAL_FACTORY_BYTES)
        return 0;
    unit_known = 1;
    unit_is = ~unit_running;
    return 1;
}

/* Every table of the block in scratch is here: it comes into force. */
static uint32_t complete(void) {
    const uint32_t i = order[next_copy_at];
    why[i] = LC_W_OK;
    phase = K_IDLE;
    kept_gen++;
    swap(LC_FLASH_A + i);
    return 1;
}

/* The next table the block in scratch names, from `e` on; none left: the block is complete. */
static uint32_t next_table(uint32_t e) {
    while (e < LC_TABLES && !(SCRATCH->cubes >> e & 1u))
        e++;
    if (e == LC_TABLES)
        return complete();
    if (!buffer(e, cur[e])) {
        refuse(LC_W_MEMORY + 16u * e);
        return 0;
    }
    entry_at_now = e;
    at = 0;
    running = ~0u;
    phase = K_TABLE;
    return 0;
}

/* The next copy's block into scratch. 1: data came into force. */
static uint32_t block_step(void) {
    if (next_copy_at == copies) { /* no copy is whole: the newest without its tables */
        phase = K_IDLE;
        take(order[0]);
        return 1;
    }
    const uint32_t i = order[next_copy_at];
    if (!read_copy(i))
        refuse(LC_W_NO_BLOCK);
    else if (!SCRATCH->cubes)
        return complete();
    else if (start_flags & FLAG_SAFE)
        refuse(LC_W_SAFE);
    else if (SCRATCH->cube_app != CAL_APP_ID)
        refuse(LC_W_APP);
    else
        phase = K_UNIT;
    return 0;
}

/* Word `n` of a packed table: stock's identity plus the offset. May leave 0..0xffff in a bad file. */
static int32_t word_at(const uint8_t *packed, uint32_t n) {
    const uint8_t *const p = packed + n / 2u * 3u;
    const uint32_t raw = (n & 1u) ? (uint32_t)p[1] >> 4 | (uint32_t)p[2] << 4 : (uint32_t)p[0] | (p[1] & 15u) << 8;
    return (int32_t)CUBE_IDENTITY[n] + (((int32_t)(raw ^ 0x800u) - 0x800) << 4);
}

/* Every point by the rule for a sent table. */
static uint32_t packed_good(const uint8_t *packed) {
    for (uint32_t i = 0; i < CUBE_WORDS; i += 3) {
        const int32_t point[3] = {word_at(packed, i), word_at(packed, i + 1), word_at(packed, i + 2)};
        if (!cube_point_good(point, CUBE_IDENTITY + i))
            return 0;
    }
    return 1;
}

static uint32_t table_step(void) {
    const uint32_t i = order[next_copy_at], e = entry_at_now;
    const uint32_t n = LC_TABLE_BYTES - at < KEEP_CHUNK ? LC_TABLE_BYTES - at : KEEP_CHUNK;
    uint8_t *const table = slot[e][cur[e]], *const to = table + at;
    for (uint32_t k = 0; k < n; k++)
        to[k] = 0x5a; /* a short read cannot pass */
    FW_FLASH_READ(copy_at(i) + LC_TABLE_AT(e) + at, n, to);
    running = cal_crc32(running, to, n);
    at += n;
    if (at < LC_TABLE_BYTES)
        return 0;
    if (~running != SCRATCH->cube_crc[e])
        refuse(LC_W_DAMAGED + 16u * e);
    else if (!packed_good(table))
        refuse(LC_W_TOO_FAR + 16u * e);
    else {
        slot_crc[e][cur[e]] = SCRATCH->cube_crc[e];
        slot_full[e][cur[e]] = 1;
        return next_table(e + 1u);
    }
    return 0;
}

uint32_t store_step(void) {
    if (phase == K_BLOCK)
        return block_step();
    if (phase == K_TABLE)
        return table_step();
    if (phase == K_UNIT && unit_step()) {
        if (SCRATCH->cube_unit != unit_is) {
            refuse(LC_W_UNIT);
            return 0;
        }
        return next_table(0);
    }
    return 0;
}

/* The sent table into the spare buffer of entry `e`, and its CRC-32. 0: no table was sent, or no memory. */
static uint32_t fill_spare(uint32_t e) {
    const uint32_t s = cur[e] ^ 1u;
    uint8_t *const to = buffer(e, s);
    if (!to || !cube_pack(to))
        return 0;
    slot_crc[e][s] = dl_crc32(to, LC_TABLE_BYTES);
    slot_full[e][s] = 1;
    return 1;
}

uint32_t store_table_stage(uint32_t e) {
    if (e >= LC_TABLES)
        return DL_E_SIZE;
    if (store_loading())
        return DL_E_STATE;
    return fill_spare(e) ? DL_E_NONE : DL_E_ORDER;
}

/* For a block by message: every table it names is found first, then the buffers change places together. */
static uint32_t keep_named(void) {
    uint32_t flip = 0;
    for (uint32_t e = 0; e < LC_TABLES; e++) {
        const uint32_t wanted = SCRATCH->cube_crc[e], spare = cur[e] ^ 1u;
        if (!(SCRATCH->cubes >> e & 1u) || has(e, cur[e], wanted))
            continue;
        if (!has(e, spare, wanted) && !(fill_spare(e) && has(e, spare, wanted)))
            return 0;
        flip |= 1u << e;
    }
    for (uint32_t e = 0; e < LC_TABLES; e++)
        cur[e] ^= flip >> e & 1u;
    kept_gen++;
    return 1;
}

uint32_t store_loading(void) { return phase != K_IDLE; }

uint32_t store_has_table(uint32_t mode) {
    const uint32_t e = mode - HDR_REFERENCE;
    return source && e < LC_TABLES && (ACTIVE->cubes >> e & 1u) && has(e, cur[e], ACTIVE->cube_crc[e]);
}

uint32_t store_keeps_tables(void) { return store_has_table(HDR_REFERENCE) || store_has_table(HDR_ZONED); }
uint32_t store_table_key(uint32_t mode) { return kept_gen << 1 | (mode == HDR_ZONED); }

void store_table_expand(uint32_t mode, uint32_t *words) {
    const uint32_t e = mode == HDR_ZONED;
    const uint8_t *const from = slot[e][cur[e]];
    for (uint32_t i = 0; i < CUBE_WORDS; i++)
        words[i] = (uint32_t)word_at(from, i);
}

void store_table_page(uint32_t mode, uint8_t *reply) {
    const uint32_t e = mode == HDR_ZONED, named = source ? ACTIVE->cubes : 0;
    const uint32_t held = store_has_table(HDR_REFERENCE) | store_has_table(HDR_ZONED) << 1;
    const uint32_t crc = named >> e & 1u ? ACTIVE->cube_crc[e] : 0;
    reply[3] = (uint8_t)(store_loading() ? LC_T_LOADING : !named ? LC_T_NONE : held == named ? LC_T_HELD : LC_T_REFUSED);
    reply[4] = why[0];
    reply[5] = why[1];
    reply[8] = (uint8_t)source;
    for (uint32_t i = 0; i < 4; i++)
        reply[9 + i] = (uint8_t)(crc >> (24u - 8u * i));
    reply[14] = (uint8_t)(held | named << 4);
}
