/* patchkit menu helper: append one selectable row to a list of the Dell UP2718Q main menu (ZUI page 1). Emulator only.
 *
 * The user file defines osd_row (where the row goes), osd_row_text() and osd_row_select(); osd_row.c does the rest.
 * The patch description must install the five hooks listed in README.md. */
#ifndef PATCHKIT_OSD_ROW_H
#define PATCHKIT_OSD_ROW_H

#include <stdint.h>

struct osd_row_config {
    uint16_t list;        /* list container window: parent of the new row */
    uint16_t first_row;   /* first row of the up/down ring */
    uint16_t last_row;    /* last row of the ring: cloned for the new row, placed below it */
    uint16_t last_label;  /* label window of that row, cloned for the new label */
    int16_t pitch;        /* row distance in pixels */
};

/* Supplied by the user file. */
extern const struct osd_row_config osd_row;
const uint16_t *osd_row_text(void);  /* label, UTF-16, zero ended; asked for on every paint */
void osd_row_select(void);           /* the row's select key; the label is repainted afterwards */

/* A word of RAM that survives menu close and reopen (not power off), for the user's own state. It is zeroed the first
 * time the menu opens. Do not use .data or .bss: the patch cave is inside the write-protected range of the stock code. */
uint32_t *osd_row_word(void);

#endif
