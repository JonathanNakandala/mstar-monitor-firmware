/* Lines, a ruler, a circle, a ring, a slanted line and a crosshair, all made of filled rectangles.
 * EMULATOR ONLY: see README.md. */
#include "draw.h"

const box demo_area = {800, 600, 640, 360};

#define INK RGB(232, 232, 232)
#define BLUE RGB(64, 144, 232)
#define ORANGE RGB(240, 144, 32)
#define GREEN RGB(0, 232, 0)
#define EDGE RGB(16, 16, 16)

/* An outline is four thin rectangles. */
static void frame(int x, int y, int w, int h, int thick, uint32_t colour)
{
    fill(x, y, w, thick, colour);
    fill(x, y + h - thick, w, thick, colour);
    fill(x, y + thick, thick, h - 2 * thick, colour);
    fill(x + w - thick, y + thick, thick, h - 2 * thick, colour);
}

/* A mark every 10 pixels, longer at 50 and at 100. */
static void ruler(void)
{
    for (int x = 10; x < demo_area.w; x += 10)
        fill(x, 0, 2, x % 100 == 0 ? 40 : x % 50 == 0 ? 28 : 16, INK);
}

/* Half the width of a circle in the row `y` above or below its middle. Whole numbers only: the chip has no floating point. */
static int half_width(int radius, int y)
{
    int x = 0;

    while ((x + 1) * (x + 1) + y * y <= radius * radius)
        x++;
    return x;
}

/* A round shape is one rectangle for each row. */
static void circle(int cx, int cy, int radius, uint32_t colour)
{
    for (int y = -radius; y <= radius; y++) {
        int half = half_width(radius, y);
        fill(cx - half, cy + y, 2 * half + 1, 1, colour);
    }
}

/* A crosshair with an open middle. The dark edge keeps it visible on a bright picture. */
static void cross(int cx, int cy)
{
    for (int side = -1; side <= 1; side += 2) {
        fill(cx + (side < 0 ? -42 : 10), cy - 4, 32, 8, EDGE);
        fill(cx - 4, cy + (side < 0 ? -42 : 10), 8, 32, EDGE);
        fill(cx + (side < 0 ? -40 : 12), cy - 2, 28, 4, GREEN);
        fill(cx - 2, cy + (side < 0 ? -40 : 12), 4, 28, GREEN);
    }
}

void demo_draw(void)
{
    frame(0, 0, demo_area.w, demo_area.h, 4, BLUE);
    ruler();
    circle(130, 200, 80, ORANGE);
    circle(320, 200, 80, BLUE);
    circle(320, 200, 60, SEE_THROUGH); /* a ring: the hole shows what is behind the menu layer */
    cross(510, 200);
    for (int x = 0; x < 600; x += 4) /* a slanted line climbs in steps */
        fill(20 + x, 335 - x / 15, 4, 4, INK);
}
