/* A 3D table received over DDC/CI (cube.h). Two halves of one allocation from the application's allocator: one holds the
 * table in force, the other receives. Only a transfer whose CRC and every word are good changes places with it, so a lost,
 * wrong, cut or repeated message changes nothing in force. Nothing here touches a register, flash or EEPROM. */
#include "cube.h"
#include "devload.h"

extern void *stock_heap_alloc(uint32_t bytes);

static uint16_t *halves; /* 2 x CUBE_WORDS, once */
static uint32_t in_force, sent_crc, sent_coding, generation, receiving, coding, expected, received, no_memory;
static uint32_t forgotten; /* the generation at the last release */

static uint16_t *scratch(void) { return halves + (in_force ^ 1u) * CUBE_WORDS; }
static uint32_t bytes_of(uint32_t c) { return c == CUBE_PACKED ? CUBE_OFFSETS : CUBE_BYTES; }

uint32_t cube_begin(uint32_t c, uint32_t crc) {
    if (c > CUBE_PACKED)
        return DL_E_SIZE;
    receiving = 0;
    if (!halves)
        halves = (uint16_t *)stock_heap_alloc(2u * CUBE_BYTES);
    no_memory = !halves;
    if (!halves)
        return DL_E_STATE;
    uint16_t *const s = scratch();
    for (uint32_t i = 0; i < CUBE_WORDS; i++) /* what is not sent stays identity */
        s[i] = c == CUBE_PACKED ? 0 : (uint16_t)CUBE_IDENTITY[i];
    coding = c;
    expected = crc;
    received = 0;
    receiving = 1;
    return DL_E_NONE;
}

uint32_t cube_data(uint32_t offset, const uint8_t *from, uint32_t count) {
    if (!receiving)
        return DL_E_STATE;
    if (offset >= bytes_of(coding) || count > bytes_of(coding) - offset)
        return DL_E_SIZE;
    uint8_t *const to = (uint8_t *)scratch();
    for (uint32_t i = 0; i < count; i++)
        to[offset + i] = from[i];
    received += count;
    return DL_E_NONE;
}

/* Turns the offsets at the start of the scratch half into words, in place: from the end, so that nothing is overwritten
 * before it is read. 0: a word outside 16 bits. */
static uint32_t unpack(void) {
    uint16_t *const s = scratch();
    const int8_t *const offsets = (const int8_t *)s;
    for (uint32_t i = CUBE_WORDS; i--;) {
        const int32_t value = (int32_t)CUBE_IDENTITY[i] + offsets[i] * CUBE_STEP;
        if (value < 0 || value > 0xffff)
            return 0;
        s[i] = (uint16_t)value;
    }
    return 1;
}

/* The strongest of red, green and blue is bright, whichever brightness weights (BT.601 or BT.2020) the scaler uses:
 * which it is has not been settled. Factors x 1024, the chroma words' longer range included. */
static uint32_t bright(const int32_t *w) {
    static const int16_t FACTORS[2][4] = {{1404, 1774, 715, 344}, {1476, 1884, 572, 165}};
    const int32_t y = w[0] - 0x1000, cb = w[1] - 0x8000, cr = w[2] - 0x8000;
    for (uint32_t k = 0; k < 2; k++) {
        const int16_t *const f = FACTORS[k];
        const int32_t need = (CUBE_BRIGHT - y) * 1024;
        if (f[0] * cr < need && f[1] * cb < need && -f[2] * cr - f[3] * cb < need)
            return 0;
    }
    return 1;
}

uint32_t cube_point_good(const int32_t *value, const uint32_t *same) {
    int32_t was[3];
    uint32_t far = 0;
    for (uint32_t c = 0; c < 3; c++) {
        const int32_t v = value[c], s = was[c] = (int32_t)same[c];
        const int32_t off = v > s ? v - s : s - v;
        if (v < 0 || v > 0xffff || (!s && v))
            return 0;
        if (off <= CUBE_LIMIT)
            continue;
        far = 1;
        if (c ? (s > 0x8000 ? v > s || v < 0x8000 : v < s || v > 0x8000) : v > s)
            return 0;
    }
    return !far || (bright(was) && bright(value));
}

static uint32_t words_good(const uint16_t *s) {
    for (uint32_t i = 0; i < CUBE_WORDS; i += 3) {
        const int32_t point[3] = {s[i], s[i + 1], s[i + 2]};
        if (!cube_point_good(point, CUBE_IDENTITY + i))
            return 0;
    }
    return 1;
}

uint32_t cube_commit(uint32_t crc) {
    if (!receiving) /* a commit whose reply was lost */
        return cube_generation() && sent_crc == crc ? DL_E_NONE : DL_E_STATE;
    receiving = 0;
    if (crc != expected || dl_crc32((const uint8_t *)scratch(), bytes_of(coding)) != crc)
        return DL_E_CRC;
    if ((coding == CUBE_PACKED && !unpack()) || !words_good(scratch()))
        return DL_E_SIZE;
    in_force ^= 1u;
    sent_crc = crc;
    sent_coding = coding;
    generation++;
    return DL_E_NONE;
}

void cube_release(void) { receiving = 0, sent_crc = 0, forgotten = generation; }

uint32_t cube_generation(void) { return generation > forgotten ? generation : 0; }

void cube_expand(uint32_t *words) {
    const uint16_t *const from = halves + in_force * CUBE_WORDS;
    for (uint32_t i = 0; i < CUBE_WORDS; i++)
        words[i] = from[i];
}

/* A word as a 12-bit offset from stock's identity, in steps of 16, two's complement. Rounding never takes a word past
 * 0xffff: the scaler would take 0x10000 as 0. */
static uint32_t offset_of(uint32_t word, uint32_t same) {
    const int32_t most = (0xffff - (int32_t)same) >> 4;
    int32_t o = ((int32_t)word - (int32_t)same + 8) >> 4;
    o = o > most ? most : o;
    o = o > 2047 ? 2047 : o < -2048 ? -2048 : o;
    return (uint32_t)o & 0xfffu;
}

uint32_t cube_pack(uint8_t *to) {
    if (!cube_generation())
        return 0;
    const uint16_t *const from = halves + in_force * CUBE_WORDS;
    for (uint32_t i = 0; i < CUBE_WORDS; i += 2) {
        const uint32_t a = offset_of(from[i], CUBE_IDENTITY[i]), b = offset_of(from[i + 1], CUBE_IDENTITY[i + 1]);
        *to++ = (uint8_t)a;
        *to++ = (uint8_t)(a >> 8 | (b & 15u) << 4);
        *to++ = (uint8_t)(b >> 4);
    }
    return 1;
}

void cube_page(uint8_t *reply) {
    const uint32_t sent = cube_generation() != 0;
    reply[6] = (uint8_t)((receiving ? CUBE_F_RECEIVING : 0) |
                         ((receiving ? coding : sent_coding) == CUBE_PACKED ? CUBE_F_PACKED : 0) |
                         (sent ? CUBE_F_SENT : 0) | (no_memory ? CUBE_F_NO_MEMORY : 0));
    reply[7] = (uint8_t)(received >> 8);
    reply[8] = (uint8_t)received;
    for (uint32_t i = 0; i < 4; i++)
        reply[9 + i] = (uint8_t)((sent ? sent_crc : 0) >> (24u - 8u * i));
}
