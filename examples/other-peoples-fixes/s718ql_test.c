/* Test only: does a picture window show video or a plain colour? Read back from the chip's register in the emulator. */
#include <stdint.h>

#define BYTE(address) (*(volatile uint8_t *)(address))

void show_video(int windows, int on); /* the address of the stock function */

unsigned test(int screen) {
    BYTE(0x307b98) = screen;
    show_video(1, 0);
    show_video(1, 1);
    return BYTE(0xa0205e64) >> 5 & 1; /* 1: window 0 shows video */
}
