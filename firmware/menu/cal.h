/* The calibrated mode: a calibration block in blank flash (livecal/calblock.py writes it), loaded into RAM for the scaler's 3D
 * table, and the saved choice in the EEPROM. The build with --calstore has all of it and ran in the emulator only. The live
 * build takes from here the built-in test tables and the way into stock's download, and never writes the EEPROM. */
#ifndef CUSTOMMENU_CAL_H
#define CUSTOMMENU_CAL_H

#include "menu.h"

/* 1 only in the build with --calstore --verified, for the emulator: the mode has not been seen working on a monitor. With 0
 * this code never writes the EEPROM and never applies a saved choice. */
#ifndef CAL_VERIFIED
#define CAL_VERIFIED 0
#endif

/* The calibration store: HDR copies A and B. livecal/calblock.py states the same numbers. */
#define CAL_COPY_A 0x00d00000u
#define CAL_COPY_B 0x00d10000u
#define CAL_OFFSET 0x2d00u /* the record's offset in its block: fwtool --fast-pages can write from here */
#define CAL_HEADER 64u
#define CAL_VERSION 1u
#define CAL_MAGIC 0x4c414355u /* "UCAL" */
#define CAL_SECTION_CUBE 1u
#define CAL_POINTS 4944u
#define CAL_CUBE_BYTES (CAL_POINTS * 6u)
#define CAL_TABLE_BYTES (CAL_POINTS * 12u) /* as stock holds it: three words of 32 bits a point */
#define CAL_LIMIT 0x3200u                  /* largest deviation of a stored word from identity (about 20 %) */
#define CAL_FLAG_TEST 1u                   /* a deliberately wrong table: never saved */

struct cal_header {
    uint32_t magic;
    uint16_t version, header_bytes;
    uint32_t body_bytes, sequence, crc, app_id, unit;
    uint8_t mode, preset, contrast, uniformity; /* measured state; mode 0 HDR */
    uint8_t inputs, encoding, range, flags;
    uint32_t date, meter;
    uint16_t sections, reserved;
    struct {
        uint16_t type, bytes;
    } section[4];
};
_Static_assert(sizeof(struct cal_header) == CAL_HEADER, "layout written by calblock.py");

/* The unit fingerprint: CRC-32 of the factory table in EEPROM. */
#define CAL_FACTORY_AT 0x8707u
#define CAL_FACTORY_BYTES 0x0f8au

/* The saved choice (two copies) and the apply marker. */
#define CAL_RECORD_A 0x1fd00u
#define CAL_RECORD_B 0x1fe00u
#define CAL_MARKER 0x1fc00u
#define CAL_MARK_TICKS 30000u /* picture for this long after the first apply: the marker is cleared */
#define CAL_KEEP_TICKS 15000u /* "Keep this calibration?" */
#define CAL_INPUTS 4u         /* DP, mDP, HDMI 1, HDMI 2 */

enum { CAL_STOCK, CAL_ON, CAL_TEST1, CAL_TEST2, CAL_TEST3, CAL_TEST4, CAL_CHOICES };
#define CAL_SENT CAL_CHOICES /* the live build: a table received over DDC/CI, not in the row's cycle */
#define CAL_STORED (CAL_CHOICES + 1u) /* ... : the table of the data in force, under a Reference mode; never a choice */

enum cal_reason {
    R_OFF,
    R_APPLIED,
    R_LOADING,
    R_WAITING,
    R_NO_BLOCK,
    R_DAMAGED,
    R_VERSION,
    R_APP,
    R_UNIT,
    R_TOO_FAR,
    R_CONTRAST,
    R_UNIFORMITY,
    R_PIP,
    R_NOT_NORMAL,
    R_HDR_ROW,
    R_SUSPENDED,
    R_NO_MEMORY,
};

/* cal.c */
void cal_tick(void);
void cal_choose(void); /* the menu row: the next choice for the current input */
void cal_off(void);    /* every input back to Stock for this session */
uint32_t cal_choice(void);
uint32_t cal_shown(void);  /* what the download is asked for: the choice, or CAL_STORED */
uint32_t cal_reason(void);
uint32_t cal_pending(void); /* a saved choice is still loading: not healthy yet */
uint32_t cal_keep_left(void); /* seconds left on the prompt, 0 none */
void cal_keep(void);
void cal_revert(void);
void cal_save(void);
void cal_forget(void); /* Back to stock: off, and the record and marker blanked */
void cal_start(void);  /* once, at the block's start */

/* cal_store.c: the EEPROM. */
struct cal_saved {
    uint8_t hdr[CAL_INPUTS]; /* CAL_STOCK or CAL_ON */
    uint32_t block;          /* the CRC of the block that was confirmed */
};
uint32_t cal_record_read(struct cal_saved *saved); /* 1: a valid record */
uint32_t cal_record_write(const struct cal_saved *saved); /* 1: written and read back */
void cal_record_clear(void);
uint32_t cal_marker_set(void); /* 1: found set, or torn */
uint32_t cal_marker_write(uint32_t set); /* 1: written and read back */

/* cal_menu.c */
void cal_text(uint32_t row, char *out);
uint32_t cal_row_greyed(uint32_t row);
void cal_row_select(uint32_t row);
void cal_screen_tick(void);

uint32_t cal_crc32(uint32_t crc, const uint8_t *p, uint32_t n); /* start with ~0, end with ~ */

#endif
