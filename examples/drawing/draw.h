/* What every demo in this folder shares: the few calls it draws with, and the functions it may define.
 * EMULATOR ONLY. For the program M2T102 of the Dell UP2718Q; every address belongs to that program. */
#ifndef DRAW_H
#define DRAW_H

#include "../../compiler/patchkit/stock/stock_up2718q.h"

/* ---- What a demo defines ---- */

typedef struct stock_osd_rect box; /* x, y, w, h in pixels of the 3840 x 2160 screen */

extern const box demo_area; /* the part of the screen that belongs to the demo, left of or above Dell's menu */
void demo_draw(void);       /* draws everything, each time any part of the area is painted */

/* These two can be left out. */
void demo_tick(uint32_t ms);            /* called all the time while the menu is open; calls redraw() when something changed */
uint32_t demo_action(uint32_t action);  /* a button; 1: the demo used it, 0: it goes to Dell's menu */

#define ACTION_UP 0x2a8u /* what the Up and Down buttons mean on the first page of Dell's menu */
#define ACTION_DOWN 0x2a9u

/* ---- What a demo can call ---- */

/* A colour. The menu keeps 5 bits each of red, green and blue, so the lowest 3 bits of a value are lost. */
#define RGB(red, green, blue) (0xff000000u | (uint32_t)(red) << 16 | (uint32_t)(green) << 8 | (uint32_t)(blue))

/* The one colour that the layer does not show: here the video is seen. Dell's program chose it, nearly black. */
#define SEE_THROUGH RGB(8, 8, 0)

/* A filled rectangle. x and y count from the corner of demo_area; what lies outside of the area is cut off. */
void fill(int x, int y, int w, int h, uint32_t colour);

enum { LEFT = 1, CENTRE = 2, RIGHT = 4 };
/* One line of text in Dell's font, in the middle of the height of the rectangle. A text that is too wide ends in "...". */
void text(int x, int y, int w, int h, uint32_t colour, int align, const uint16_t *words);

/* Any drawing request of the firmware: its kind (2 fill, 6 text) and the record that the kind needs. */
void request(uint32_t kind, const void *record, int x, int y, int w, int h);

/* Asks for this part of the area to be painted again soon. Only parts asked for reach the screen. */
void redraw(int x, int y, int w, int h);

#endif
