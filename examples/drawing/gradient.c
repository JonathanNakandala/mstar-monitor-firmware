/* Colour gradients: across, down, diagonal, there and back, on a level bar, and beside one made of thin rectangles.
 * EMULATOR ONLY: see README.md. The emulator's gradients are approximate: how the chip rounds and dithers is not known. */
#include "draw.h"

const box demo_area = {800, 600, 640, 400};

#define BLUE RGB(16, 32, 64)
#define AMBER RGB(248, 184, 64)
#define BLACK RGB(0, 0, 0)
#define WHITE RGB(255, 255, 255)

/* The styles that the firmware knows. The chip draws a gradient itself: a start colour and a step for each pixel. */
enum { ACROSS = 2, DOWN = 4, ACROSS_AND_BACK = 0x16, DOWN_AND_BACK = 0x32, DIAGONAL = 0x64 };

static void gradient(int x, int y, int w, int h, uint32_t from, uint32_t to, uint32_t style)
{
    const uint32_t record[3] = {from, to, style};

    request(2, record, x, y, w, h);
}

/* A part of a level bar, drawn as the firmware draws its own: kind 5, with a longer record. The zeros mean square corners. */
static void bar_part(int x, int y, int w, int h, uint32_t from, uint32_t to, uint32_t style)
{
    const uint32_t record[6] = {from, to, style, 0, 0, 0};

    request(5, record, x, y, w, h);
}

/* The same without the chip's help: one plain rectangle for each of the 32 levels that the menu has, black to white. */
static void thin_rectangles(int x, int y, int w, int h)
{
    for (int level = 0; level < 32; level++) {
        int left = w * level / 32, right = w * (level + 1) / 32;
        uint32_t grey = (uint32_t)level * 8;

        fill(x + left, y, right - left, h, RGB(grey, grey, grey));
    }
}

void demo_draw(void)
{
    fill(0, 0, demo_area.w, demo_area.h, RGB(48, 48, 56));

    gradient(20, 20, 600, 50, BLUE, AMBER, ACROSS);

    gradient(20, 90, 135, 100, BLUE, AMBER, DOWN);
    gradient(175, 90, 135, 100, BLUE, AMBER, DIAGONAL);
    gradient(330, 90, 135, 100, BLUE, AMBER, ACROSS_AND_BACK);
    gradient(485, 90, 135, 100, BLUE, AMBER, DOWN_AND_BACK);

    /* A level bar at 70 %: the empty bar, then the level over it. */
    bar_part(20, 215, 600, 30, RGB(16, 16, 24), RGB(16, 16, 24), 1);
    bar_part(20, 215, 420, 30, RGB(32, 160, 72), RGB(232, 80, 48), ACROSS);

    /* Above: the chip, one request. Below: 32 requests. */
    gradient(20, 270, 600, 50, BLACK, WHITE, ACROSS);
    thin_rectangles(20, 330, 600, 50);
}
