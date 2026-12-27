/* The Custom menu as code for one of the manager's two copies (firmware/loader): menu, test patterns and the features, one
 * block at 0x534000. Dell UP2718Q. Shared by all its sources. What has been seen on a monitor and what only in the emulator:
 * docs/dell-up2718q/custom-firmware.md.
 *
 * Gates: every feature is Stock (or follows the HDR mode) after every start and nothing is saved. A feature's hooks are
 * written only when it first leaves that; "Custom features: Off" puts every feature back. Set VCP EA to
 * FE40 (the manager stops calling) makes every hook pass through. */
#ifndef CUSTOMMENU_BLOCK_H
#define CUSTOMMENU_BLOCK_H

#include <stdint.h>
#include "stock_up2718q.h"

/* The manager's state: its first byte is the phase, 3 while this block is called (slot.py ACTIVE). Then the slot. */
#define MANAGER_PHASE (*(volatile const uint8_t *)0x00532520u)
#define MANAGER_WHICH (*(volatile const uint8_t *)0x00532521u)
#define SLOT_SEQUENCE (*(volatile const uint32_t *)(0x00534000u - 32u + 24u)) /* the header copy below the body */
/* Why the manager passed a copy over (slot.py E_*; 0: its header is good), and the copy's header as read. */
#define MANAGER_WHY(which) (*(volatile const uint8_t *)(0x00532523u + (which)))
#define COPY_NO_MAGIC 1u
#define COPY_NOT_READ 8u
#define COPY_MAGIC(which) (*(volatile const uint32_t *)(0x00533fa0u + 32u * (which)))
#define FLAG_SAFE 1u
#define FLAG_ASIDE 2u

static inline uint32_t live(void) { return MANAGER_PHASE == 3u; }

/* Hook groups (build_custom.py): a group's hooks are written together, once. */
#define G_MENU 1u
#define G_ZONES 2u /* 0x2dea6a: shared by the HDR modes and dimming */
#define G_DDC 4u   /* 0x210643: VCP E7 and EF, and FE40 while low latency may be on */
#define G_LUT 8u   /* the LUT 0 builder: tone and HDR modes */
#define G_TONE 16u /* metadata, source primaries and EDID */
#define G_MODES 32u
#define G_DIM 64u
#define G_CAL 128u /* the calibrated and live builds: the 3D table call at 0x2b8eb8 and the factory reset */
#define G_LAG 256u /* the frame sync selector's call of the mode routine */
/* The fixes (fixes.c), written at load where their places are stock. */
#define G_FIX_DDC 512u
#define G_FIX_RESET 1024u
#define G_FIX_STANDBY 2048u
#define G_FIX_FSLIMIT 4096u
#define G_FIX_RANGE 65536u /* recipes/hdr_rgb_range: no row of its own, off with FE40 only */
#define G_FIXES (G_FIX_DDC | G_FIX_RESET | G_FIX_STANDBY | G_FIX_FSLIMIT | G_FIX_RANGE)
#define G_OVERSCAN 8192u /* written when overscan is first turned off */
#define G_SDR_DIM 16384u /* recipes/sdr_dimming's two sites */
#define G_STEPS 32768u   /* recipes/led_steps' two sites */
#define G_UNIFORMITY 131072u /* recipes/uniformity_in_hdr, without its VCP E6 */
uint32_t hooks_foreign(uint32_t groups); /* those of `groups` with a place that does not hold the stock bytes */
void hooks_install(uint32_t groups);
#ifdef LIVECAL
uint32_t hooks_written(void); /* the groups in place */
#endif

/* HDR modes: VCP E7 numbers. "Zoned" is Reference with local dimming. */
#define HDR_STOCK 0u
#define HDR_CALIBRATED 1u
#define HDR_REFERENCE 2u
#define HDR_ZONED 3u
#define HDR_PLEASING 4u

#define LOOK_NATURAL 0u
#define LOOK_LIVELY 1u
#define LOOK_VIVID 2u

/* The Backlight settings; 0 is Auto, which follows the HDR mode. */
enum { BL_DIMMING, BL_RESPONSE, BL_HIGHLIGHTS, BL_COUNT };
#define BL_AUTO 0u
#define BL_DIM_ON 1u
#define BL_DIM_UNIFORM 2u
#define BL_STOCK 1u /* Response and Highlights */
#define BL_FAST 2u  /* Response */
#define BL_BOOST 2u /* Highlights */

/* Features (hdr.c, backlight.c, latency.c). */
uint32_t hdr_mode(void);    /* HDR_* */
uint32_t hdr_on_screen(void); /* the mode while an HDR picture shows it, else HDR_STOCK */
uint32_t hdr_active(void);  /* stock's HDR processing is on */
uint32_t vivid_set(void);   /* stock Smart HDR Vivid is the setting */
uint32_t hdr_choice(void);  /* hdr_tone's byte: bits 0..1 tone, bit 4 HLG */
uint32_t hdr_look(void);    /* LOOK_* */
#ifdef LIVECAL
uint32_t hdr_limit(uint32_t mode); /* curves.c: a Reference mode's peak in cd/m2 */
#endif
void hdr_mode_set(uint32_t mode);
#ifdef LIVECAL
uint32_t hdr_mode_free(uint32_t mode); /* choosing it changes no stock setting */
#endif
void hdr_choice_set(uint32_t value);
void hdr_look_set(uint32_t look);
void features_off(void);

extern volatile uint32_t backlight[BL_COUNT];
void backlight_next(uint32_t which);
uint32_t backlight_auto(uint32_t which); /* what Auto means now: BL_* */
#ifdef LIVECAL
void backlight_set(uint32_t which, uint32_t value);
uint32_t backlight_uniform(void); /* every zone is asked full on the picture that shows now */
#endif
uint32_t backlight_greyed(uint32_t which); /* why a setting cannot be chosen now: 0, or BL_GREY_* */
#define BL_GREY_SDR 1u
#define BL_GREY_UNIFORM 2u
#define BL_GREY_FORBIDDEN 3u /* Boost with Reference or Calibrated, and on stock Vivid where it adds nothing */

extern uint32_t lag_on; /* low latency: not saved */
void lag_set(uint32_t on);
uint32_t lag_engaged(void); /* frame sync mode 9 is in use */
void lag_tick(void);

#endif
