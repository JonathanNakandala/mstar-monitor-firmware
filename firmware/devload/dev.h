/* What the custom menu's developer build calls (firmware/menu, under DEVLOAD). The receiver, the interpreter and the
 * gates are in this directory; a normal build compiles none of them. */
#ifndef DEVLOAD_DEV_H
#define DEVLOAD_DEV_H

#include <stdint.h>
#include "devload.h"

#ifdef LIVECAL
#include "../livecal/live_screen.h"
#else
#define DEV_ENTRY_TEXT "Developer mode >" /* the home screen's row */
#define DEV_TITLE_TAG " dev"
#define DEV_ROWS 8u
static inline void dev_select(uint32_t row) { (void)row; } /* the arming row acts on a hold, in the block's tick */
enum { D_ARM, D_STATE, D_PROGRAM, D_VALUE, D_LAST, D_FAULTS, D_LOG, D_CURVE };
#endif

extern struct dl dev;
extern uint32_t dev_curve_applied;

void dev_tick(void);                  /* every main loop pass */
uint32_t dev_ddc(uint32_t port);      /* in front of block_ddc */
void dev_build_lut(uint32_t *lut);    /* in front of block_build_lut */
void dev_text(uint32_t row, char *out);
uint32_t dev_greyed(uint32_t row);
const char *dev_title(void);          /* 0 while disarmed */

#endif
