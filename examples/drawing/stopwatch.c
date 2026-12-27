/* A small readout that keeps counting: seconds and tenths since the menu was first called, in digits made of bars.
 * EMULATOR ONLY: see README.md. */
#include "draw.h"

const box demo_area = {40, 40, 300, 100};

#define ON RGB(80, 232, 112)
#define OFF RGB(24, 40, 32)

static uint32_t started, tenths;

/* The seven bars of a digit: one bit each for top, upper left, upper right, middle, lower left, lower right, bottom. */
static const uint8_t digits[10] = {0x77, 0x24, 0x5d, 0x6d, 0x2e, 0x6b, 0x7b, 0x25, 0x7f, 0x6f};
static const struct { uint8_t x, y, w, h; } bars[7] = {
    {6, 0, 28, 6}, {0, 6, 6, 26}, {34, 6, 6, 26}, {6, 32, 28, 6}, {0, 38, 6, 26}, {34, 38, 6, 26}, {6, 64, 28, 6}};

static void digit(int x, int y, uint32_t value)
{
    for (int bar = 0; bar < 7; bar++)
        fill(x + bars[bar].x, y + bars[bar].y, bars[bar].w, bars[bar].h, digits[value] >> bar & 1 ? ON : OFF);
}

/* Called very often. It asks for a new picture only when the number changes, ten times a second. */
void demo_tick(uint32_t ms)
{
    uint32_t now;

    if (!started)
        started = ms;
    now = (ms - started) / 100;
    if (now == tenths)
        return;
    tenths = now;
    redraw(0, 0, demo_area.w, demo_area.h);
}

void demo_draw(void)
{
    uint32_t left = tenths;
    int x = 244;

    fill(0, 0, demo_area.w, demo_area.h, RGB(8, 16, 16));
    for (int place = 0; place < 5; place++, left /= 10) {
        digit(x, 15, left % 10);
        x -= place == 0 ? 64 : 54; /* room for the point */
    }
    fill(230, 79, 6, 6, ON);
}
