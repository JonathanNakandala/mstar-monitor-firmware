/* The stock-fault fixes as run-time hooks, and the two options that sit beside them (fixes.c). The fixes are on after
 * every start and the options off; nothing is saved. What they cannot do: anything before the block loads (30 s of main
 * loop). */
#ifndef CUSTOMMENU_FIXES_H
#define CUSTOMMENU_FIXES_H

#include "block.h"

/* One byte each, in the loader's reserved RAM, read by the fixes' assembly too (menu_sites.py: FIX_BYTES). Only what
 * fixes_start wrote this session is ever read: the hooks do not exist before. */
#define FIX_BYTE ((volatile uint8_t *)0x00533590u)
enum { FIX_DDC, FIX_RESET, FIX_STANDBY, FIX_FSLIMIT, FIXES, OPT_OVERSCAN = FIXES };

static inline uint32_t fix_on(uint32_t which) { return live() && FIX_BYTE[which]; }

void fixes_start(void);              /* once, after the block's own check: hooks every fix whose places are stock */
uint32_t fix_missing(uint32_t which); /* 1: its places did not hold stock bytes (the fix is in flash), not hooked */
void fix_toggle(uint32_t which);

uint32_t overscan_off(void);
void overscan_set(uint32_t off);
uint32_t pixcomp_on(void); /* the two hardware enable bits */
void pixcomp_set(uint32_t on);
uint32_t uniformity_on(void); /* Uniformity Compensation kept through the next HDR entry (uniform_block.c) */
void uniformity_set(uint32_t on);
/* The two backlight recipes, by the words their code reads. */
enum { SDR_OFF, SDR_ACCURATE, SDR_DEEP, SDR_CHOICES };
#ifdef BACKLIGHT_RECIPES /* a separate build: they change the LED frame, which the slot check's `drive` rule refuses */
uint32_t sdr_dim_choice(void);
void sdr_dim_set(uint32_t choice);
uint32_t steps_on(void);
void steps_set(uint32_t on);
#else
static inline uint32_t sdr_dim_choice(void) { return SDR_OFF; }
static inline void sdr_dim_set(uint32_t choice) { (void)choice; }
static inline uint32_t steps_on(void) { return 0; }
static inline void steps_set(uint32_t on) { (void)on; }
#endif

#endif
