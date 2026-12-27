/* What cal_load.c holds for cal.c. */
#ifndef CUSTOMMENU_CAL_LOAD_H
#define CUSTOMMENU_CAL_LOAD_H

#include "cal.h"

#define HOLDS_NOTHING 0u
#define HOLDS_BLOCK 1u
#define HOLDS_TEST 2u /* + the test's number */
#define HOLDS_SENT 6u /* the live build: the received table, with its generation above bit 8 */
#define HOLDS_STORED 7u /* ... the table of the data in force, likewise */

struct cal_table {
    uint32_t *words; /* from the application's allocator, once */
    uint32_t holds;  /* 0 while being written */
    uint32_t reason; /* why nothing is held */
    const struct cal_header *header;
};
extern struct cal_table cal_table_state;

void cal_load_block(void);
void cal_load_test(uint32_t test);
#ifdef LIVECAL
void cal_load_sent(uint32_t holds);
void cal_load_stored(uint32_t holds);
#endif
void cal_load_stop(void);
void cal_load_step(void); /* one piece */
uint32_t cal_loading(void);

#endif
