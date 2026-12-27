/* Dell S718QL projector, firmware M0R005: a black screen without a signal, instead of a blue one. */
#include <stdint.h>

#define SCREEN (*(volatile uint8_t *)0x307b98) /* 4 and 11: the pages "no signal" */

void stock_show_video(int windows, int on); /* on = 0: the windows show one plain colour */
void stock_plain_colour(int windows, int colour);

void show_video(int windows, int on) {
    if (SCREEN == 4 || SCREEN == 11)
        on = 0;
    stock_show_video(windows, on);
}

void plain_colour(int windows, int colour) {
    (void)colour;
    stock_plain_colour(windows, 0); /* 3 bits red, 3 green, 2 blue: 0 is black */
}
