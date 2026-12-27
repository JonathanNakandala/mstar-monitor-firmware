/* The live build of the Custom menu (docs/dell-up2718q/live-calibration.md): calibration data of format 2, received
 * over DDC/CI into RAM or read from flash, and applied by one path. Compiled with -DDEVLOAD -DLIVECAL: it takes developer
 * mode's place, its arming and its message checks (devload/frame.c, devload/arm.c), and holds no interpreter.
 * Nothing here writes flash or EEPROM. */
#ifndef LIVECAL_LIVE_H
#define LIVECAL_LIVE_H

#include <stdint.h>

#define LC_VERSION 2u  /* the data format, in the status reply */
#define LC_ENTRIES 3u  /* Reference, Reference zoned, Pleasing */
#define LC_HEADER 64u
#define LC_BYTES 3696u /* the whole block */
#define LC_COPY_A 0x00a30000u
#define LC_COPY_B 0x00a40000u
#define LC_TABLES 2u /* 3D tables: Reference and Reference zoned */
#define LC_TABLE_AT(e) (0x4000u + (e) * 0x5800u) /* a copy's table of entry e, from the copy's start */
#define LC_TABLE_BYTES 22248u /* 4,944 points of three 12-bit offsets from stock's identity in steps of 16, two in
                               * three bytes: identity is exact, any word at most 8 of 65,536 off, range -32768..32752 */

enum lc_source { LC_NONE, LC_FLASH_A, LC_FLASH_B, LC_LIVE };
enum lc_base { LC_BASE_DEFAULTS, LC_BASE_ACTIVE };
enum lc_command { LC_C_STATUS, LC_C_BEGIN, LC_C_DATA, LC_C_COMMIT, LC_C_DROP, LC_C_STOCK, LC_C_STAGES,
                  LC_C_GET, LC_C_SET,
                  LC_C_CUBE_SELECT, LC_C_CUBE_BEGIN, LC_C_CUBE_DATA, LC_C_CUBE_COMMIT, LC_C_CUBE_KEEP };

struct lc_switches {
    uint8_t on, strength; /* LS_*; the strength only with LS_STRENGTH, else 0 */
};

/* store.c, part of hdr.c. None of these touches a register. */
struct lc_switches store_switches(uint32_t mode); /* of the data in force; all 0 without data or an entry */
void store_flash_load(void);                /* the newer good flash copy, or none, comes into force */
uint32_t store_begin(uint32_t base);        /* 1: a scratch copy of the base is ready to be written */
void store_write(uint32_t offset, const uint8_t *from, uint32_t count);
uint32_t store_commit(uint32_t crc);        /* LC_COMMIT_*: only with OK is the scratch copy in force */
enum lc_commit { LC_COMMIT_BAD, LC_COMMIT_OK, LC_COMMIT_NO_TABLE };

/* keep.c, part of store.c: the 3D table of the data in force. */
enum lc_table { LC_T_NONE, LC_T_LOADING, LC_T_HELD, LC_T_REFUSED };
/* Why a copy did not come with its tables; in the page, plus 16 for the Reference zoned table. */
enum lc_why { LC_W_OK, LC_W_NOT_READ, LC_W_NO_BLOCK, LC_W_DAMAGED, LC_W_TOO_FAR, LC_W_APP, LC_W_UNIT, LC_W_SAFE,
              LC_W_MEMORY };
uint32_t store_step(void);             /* one piece of a flash load with a table; 1: data came into force */
uint32_t store_loading(void);
uint32_t store_has_table(uint32_t mode);  /* the data in force has a table for this mode, and it is here */
uint32_t store_table_key(uint32_t mode);  /* another number for another table */
uint32_t store_keeps_tables(void);        /* any table in force */
void store_table_expand(uint32_t mode, uint32_t *words); /* ... as stock's download takes it */
uint32_t store_table_stage(uint32_t entry); /* the sent table, kept for a block to come; DL_E_* */
void store_table_page(uint32_t mode, uint8_t *reply);    /* bytes 3..5, 8..12 and 14 of page 4 */
uint32_t store_source(void);                /* LC_* */
uint32_t store_crc(void);                   /* of the data in force; 0: none */
uint32_t store_start_mode(void);            /* HDR_*; Stock without data */

/* apply.c, part of hdr.c. */
extern uint32_t live_loads;   /* loads of stock's HDR tables since the data in force last changed */
extern uint32_t live_applied; /* the CRC of the data the last load wrote; 0: stock's tables stand */
void live_start(void);        /* once, at the block's start */
void live_load_tick(void);    /* every main loop pass: the rest of a flash load */
void live_changed(void);      /* the data in force is another one */
void live_stock(void);        /* every feature off, as the menu's Back to stock; the master stays on, and with it the session */
/* stages.c, part of hdr.c. */
#define LS_SIX_OFF 1u        /* six-colour saturation block off */
#define LS_CURVE_OFF 2u      /* brightness-only curve off */
#define LS_MATCHED 4u        /* return conversion that matches the forward one */
#define LS_STRENGTH 8u       /* LS_MATCHED with less colour: 35..50 of stock's saturation slider */
#define LS_ALL 15u
#define LS_LEAST 35u         /* of the strength */
#define LS_MOST 50u
#define LS_NEUTRAL 16u       /* in the status only */
#define LS_REPLACED 32u
#define LS_UNIFORM 64u  /* the backlight: every zone is asked full now */
#define LS_DIM_SET 128u /* Dimming is not on Auto */
extern uint32_t live_stages, live_strength; /* in force now */
extern uint32_t live_stages_manual;         /* ... set by a message, not by the data */
uint32_t live_stages_set(uint32_t stages, uint32_t strength); /* by a message, until stock's next load; 0: refused */
void live_stages_release(void);             /* what a message set gives way to the data's switches again */
void live_stages_clear(void);               /* all off; stock's next load brings the data's */
void live_stages_tick(void);
void live_stages_leave(void);
uint32_t live_stages_status(void);
struct live_view {
    uint32_t mode, hdr, shown, look, loads, applied, backlight; /* shown: the mode has an HDR picture; backlight: LS_UNIFORM, LS_DIM_SET */
};
void live_look(struct live_view *v);

/* settings.c: the menu's rows over DDC/CI. The numbers are part of the messages. */
enum lv_setting { LV_MODE, LV_TONE, LV_HLG, LV_LOOK, LV_DIMMING, LV_RESPONSE, LV_HIGHLIGHTS, LV_COUNT };
#define LV_PAGE_SETTINGS 0xe0u /* byte 2 of the reply; no state | version byte looks like it */
#define LV_PAGE_IDENTITY 0xe1u
#define LV_PAGE_SWITCHES 0xe2u
#define LV_PAGE_CUBE 0xe3u
#define LV_PAGE_STORED 0xe4u
enum lv_in_force { LV_F_HDR = 1, LV_F_DATA = 2, LV_F_ZONES_FULL = 4, LV_F_FAST = 8, LV_F_BOOST = 16 };
enum lv_others { LV_O_LATENCY = 1, LV_O_LATENCY_NOW = 2, LV_O_OVERSCAN = 4, LV_O_PIXCOMP = 8, LV_O_UNIFORMITY = 16,
                 LV_O_HEAT = 32, LV_O_PATTERN = 64 };
uint32_t live_setting_set(uint32_t which, uint32_t value); /* DL_E_* */
void live_settings_page(uint8_t *reply);
void live_identity_page(uint8_t *reply); /* live_glue.c */
void live_switches_page(uint8_t *reply);
uint32_t live_others(void);              /* LV_O_* */
void live_menu_changed(void);            /* the open screen is painted again */
extern uint32_t live_loaded_mode;        /* the HDR mode whose tables stock's last load wrote */
extern volatile uint32_t zones_full;     /* backlight.c: the last zone step, in the interrupt, asked every zone full */

#endif
