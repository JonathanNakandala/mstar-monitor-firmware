/* Two more HDR choices for the Dell UP2718Q: "Calibrated" and "Reference". README.md says what was tried where.
 * Shared by modes.c (what the choices do) and rows.c (the two menu rows). */
#ifndef HDR_MODES_H
#define HDR_MODES_H

#include "stock_up2718q.h"

#define MODE_STOCK 0u /* stock behaviour; the value after every start */
#define MODE_CALIBRATED 1u
#define MODE_REFERENCE 2u

/* One choice's data, as stored in flash (firmware/livecal/format1.py writes it). */
#define HAS_MATRIX 1u
#define HAS_TABLE 2u
struct profile {
    uint16_t flags, contrast, blend, peak; /* blend 0..256: zone block average .. maximum; peak: roll-off nit, 0 none */
    int16_t matrix[9];                     /* Q10, as the stock record holds it */
    uint16_t pad;
    uint8_t table[960]; /* three packed 256-entry channels, as stock record 0x17 holds them */
};
struct profile_block {
    uint8_t magic[4]; /* "HDRP" */
    uint16_t version, length;
    uint32_t crc; /* CRC-32 (reflected, 0xEDB88320, init and final xor ~0) of the bytes after this field */
    struct profile choice[2];
};
_Static_assert(sizeof(struct profile) == 988 && sizeof(struct profile_block) == 1988, "layout written by format1.py");

struct state {
    uint32_t magic;
    uint8_t mode, pinned, tone, advertised; /* tone, advertised: hdr_tone's two bytes */
    uint32_t loaded;                         /* the flash block passed its checks */
#ifndef MODES_DATA_EXTERNAL /* an including build may hold the data itself (firmware/livecal) */
    struct profile_block data;
#endif
};

/* Page 1 ids: stock count, then three windows (row, label, mark) for each new row. */
#define STOCK_COUNT 1221u
#define NEW_ROWS 2u
#define ROW(i) (STOCK_COUNT + 3u * (i))
#define LABEL(i) (ROW(i) + 1u)
#define MARK(i) (ROW(i) + 2u)
#define NEW_COUNT ROW(NEW_ROWS)

/* One block from the application's malloc: the relocated page 1 tables, the new rows' navigation and our state. The
 * page's window list pointer (writable image data, reloaded at every boot) says where it is. */
#define AT_POSITIONS (NEW_COUNT * 20u)
#define AT_STYLES (AT_POSITIONS + NEW_COUNT * 12u)
#define AT_NAV (AT_STYLES + NEW_COUNT * 12u)
#define AT_STATE (AT_NAV + NEW_ROWS * 8u)
#define BLOCK_BYTES (AT_STATE + sizeof(struct state))

#define PAGE1 stock_osd_tables[1]
#define SETTINGS (*(volatile const uint8_t *const *)0x3bfd70)
#define S_SMART_HDR 0xc3cu /* high byte of settings word A: 0x80 on, 0x10 Vivid */

struct state *state_get(void);    /* 0 while nothing was allocated, or the block is not ours */
struct state *state_ensure(void); /* main loop only: allocates once; 0 if not possible */
uint32_t modes_selected(void);    /* the mode, if Smart HDR Normal is the setting; else MODE_STOCK */
void modes_select(uint32_t mode);

#endif
