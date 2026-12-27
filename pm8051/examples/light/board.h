/* A MADE-UP board. No monitor has these registers: they exist only in light_board.py and in the test. */
#ifndef BOARD_H
#define BOARD_H

__xdata __at(0x8000) volatile unsigned char BUTTON; /* 1 while the button is held */
__xdata __at(0x8001) volatile unsigned char LIGHT;  /* brightness of the light, 0 to 255 */

#endif
