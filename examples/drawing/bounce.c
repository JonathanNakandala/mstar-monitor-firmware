/* A ball that moves, driven by the firmware's millisecond counter.
 * EMULATOR ONLY: see README.md. */
#include "draw.h"

const box demo_area = {800, 600, 640, 240};

#define SIZE 40
#define FRAME_MS 40 /* 25 pictures a second */

static int x = 20, y = 20, step_x = 8, step_y = 6;
static uint32_t last;

/* Moves by one step and turns round at the edge. */
static int move(int *at, int step, int end)
{
    *at += step;
    if (*at < 0 || *at > end - SIZE) {
        *at -= 2 * step;
        return -step;
    }
    return step;
}

void demo_tick(uint32_t ms)
{
    if (ms - last < FRAME_MS) /* right even when the counter starts again at 0 */
        return;
    last = ms;
    redraw(x, y, SIZE, SIZE); /* where the ball was: this wipes it away */
    step_x = move(&x, step_x, demo_area.w);
    step_y = move(&y, step_y, demo_area.h);
    redraw(x, y, SIZE, SIZE); /* where it is now */
}

void demo_draw(void)
{
    fill(0, 0, demo_area.w, demo_area.h, RGB(24, 56, 48));
    fill(demo_area.w / 2 - 2, 0, 4, demo_area.h, RGB(120, 160, 144)); /* the ball passes over this line and leaves it whole */
    fill(x + 8, y, SIZE - 16, SIZE, RGB(248, 208, 64));
    fill(x + 3, y + 3, SIZE - 6, SIZE - 6, RGB(248, 208, 64));
    fill(x, y + 8, SIZE, SIZE - 16, RGB(248, 208, 64));
}
