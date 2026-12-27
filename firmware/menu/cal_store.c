/* The saved choice and the apply marker in the EEPROM. No stock write is seen at these addresses, which does not prove
 * them free: bytes that are neither blank nor ours are never written. Written only by a CAL_VERIFIED build. */
#include "cal.h"

#ifdef LIVECAL /* the live build never writes the EEPROM: stock's routine is not even linked */
static uint32_t fw_eeprom_write(uint32_t offset, const void *from, uint32_t length) {
    return (void)offset, (void)from, length & 0u;
}
#else
extern uint32_t fw_eeprom_write(uint32_t offset, const void *from, uint32_t length);
#endif

struct record {
    uint8_t magic[4]; /* 'C' 'S', version 1, 0 */
    uint32_t sequence;
    uint8_t choice[CAL_INPUTS][2]; /* SDR (always stock), HDR */
    uint32_t block, crc;
};
_Static_assert(sizeof(struct record) == 24, "one page write");

static const uint8_t record_magic[4] = {'C', 'S', 1, 0};

uint32_t cal_crc32(uint32_t crc, const uint8_t *p, uint32_t n) {
    while (n--) {
        crc ^= *p++;
        for (uint32_t k = 0; k < 8; k++)
            crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return crc;
}

/* Each magic byte is ours or erased: our record, blank, or our own write cut short. */
static uint32_t may_write(const uint8_t *found, const uint8_t *magic, uint32_t n) {
    for (uint32_t i = 0; i < n; i++)
        if (found[i] != magic[i] && found[i] != 0xff)
            return 0;
    return 1;
}

static uint32_t valid(const struct record *r) {
    for (uint32_t i = 0; i < 4; i++)
        if (r->magic[i] != record_magic[i])
            return 0;
    return r->crc == ~cal_crc32(~0u, (const uint8_t *)r, sizeof *r - 4u);
}

/* The newer valid copy's index, or -1. */
static int32_t newest(struct record r[2]) {
    fw_eeprom_read(CAL_RECORD_A, &r[0], sizeof r[0]);
    fw_eeprom_read(CAL_RECORD_B, &r[1], sizeof r[1]);
    const uint32_t a = valid(&r[0]), b = valid(&r[1]);
    if (a && b)
        return (int32_t)(r[1].sequence - r[0].sequence) > 0 ? 1 : 0;
    return a ? 0 : b ? 1 : -1;
}

uint32_t cal_record_read(struct cal_saved *saved) {
    struct record r[2];
    const int32_t n = newest(r);
    if (n < 0)
        return 0;
    for (uint32_t i = 0; i < CAL_INPUTS; i++)
        saved->hdr[i] = r[n].choice[i][1] == CAL_ON ? CAL_ON : CAL_STOCK;
    saved->block = r[n].block;
    return 1;
}

/* Into the copy that is not the newest; if that one holds someone else's bytes, nothing is written. */
uint32_t cal_record_write(const struct cal_saved *saved) {
    struct record r[2], back;
    const int32_t n = newest(r);
    const uint32_t to = n == 0 ? 1u : 0u, at = to ? CAL_RECORD_B : CAL_RECORD_A;
    if (!may_write(r[to].magic, record_magic, 4))
        return 0;
    struct record out;
    for (uint32_t i = 0; i < 4; i++)
        out.magic[i] = record_magic[i];
    out.sequence = n < 0 ? 1u : r[n].sequence + 1u;
    for (uint32_t i = 0; i < CAL_INPUTS; i++) {
        out.choice[i][0] = CAL_STOCK;
        out.choice[i][1] = saved->hdr[i];
    }
    out.block = saved->block;
    out.crc = ~cal_crc32(~0u, (const uint8_t *)&out, sizeof out - 4u);
    fw_eeprom_write(at, &out, sizeof out);
    fw_eeprom_read(at, &back, sizeof back);
    for (uint32_t i = 0; i < sizeof out; i++)
        if (((const uint8_t *)&out)[i] != ((const uint8_t *)&back)[i])
            return 0;
    return 1;
}

/* The older copy first: a cut in between leaves the newest choice, as before. */
void cal_record_clear(void) {
    struct record r[2];
    const int32_t n = newest(r);
    uint8_t blank[sizeof(struct record)];
    for (uint32_t i = 0; i < sizeof blank; i++)
        blank[i] = 0xff;
    const uint32_t first = n == 0 ? 1u : 0u;
    for (uint32_t k = 0; k < 2; k++) {
        const uint32_t copy = first ^ k;
        uint32_t used = 0;
        for (uint32_t i = 0; i < sizeof(struct record); i++)
            used |= ((const uint8_t *)&r[copy])[i] != 0xff;
        if (used && may_write(r[copy].magic, record_magic, 4))
            fw_eeprom_write(copy ? CAL_RECORD_B : CAL_RECORD_A, blank, sizeof blank);
    }
}

/* 'C' 'M', state, ~state. Ours but neither clear nor blank counts as set. */
uint32_t cal_marker_set(void) {
    uint8_t m[4];
    fw_eeprom_read(CAL_MARKER, m, 4);
    const uint32_t blank = m[0] == 0xff && m[1] == 0xff && m[2] == 0xff && m[3] == 0xff;
    const uint32_t clear = m[0] == 'C' && m[1] == 'M' && m[2] == 0 && m[3] == 0xff;
    return !blank && !clear;
}

uint32_t cal_marker_write(uint32_t set) {
    static const uint8_t magic[2] = {'C', 'M'};
    uint8_t m[4], back[4];
    fw_eeprom_read(CAL_MARKER, m, 4);
    if (!may_write(m, magic, 2))
        return 0;
    m[0] = 'C';
    m[1] = 'M';
    m[2] = (uint8_t)(set != 0);
    m[3] = (uint8_t)~m[2];
    fw_eeprom_write(CAL_MARKER, m, 4);
    fw_eeprom_read(CAL_MARKER, back, 4);
    return back[0] == m[0] && back[1] == m[1] && back[2] == m[2] && back[3] == m[3];
}
