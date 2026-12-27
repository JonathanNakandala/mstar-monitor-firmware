/* A level bar that follows the Up and Down buttons.
 * EMULATOR ONLY: see README.md. */
#include "draw.h"

const box demo_area = {800, 600, 640, 120};

#define STEP 5
#define BAR_X 20
#define BAR_W 600
#define INNER (BAR_W - 8)

static int level = 50; /* 0 to 100 */

/* While the demo runs, Up and Down belong to it. Every other button still works Dell's menu. */
uint32_t demo_action(uint32_t action)
{
    if (action == ACTION_UP)
        level = level + STEP > 100 ? 100 : level + STEP;
    else if (action == ACTION_DOWN)
        level = level - STEP < 0 ? 0 : level - STEP;
    else
        return 0;
    redraw(0, 0, demo_area.w, demo_area.h); /* without this the new level would stay in the hidden buffer */
    return 1;
}

void demo_draw(void)
{
    uint32_t colour = level > 80 ? RGB(232, 80, 48) : level > 40 ? RGB(240, 184, 48) : RGB(64, 184, 88);
    int filled = INNER * level / 100;

    fill(0, 0, demo_area.w, demo_area.h, RGB(32, 40, 56));
    fill(BAR_X, 30, BAR_W, 40, RGB(200, 200, 200));                       /* the edge */
    fill(BAR_X + 4, 34, INNER, 32, RGB(16, 16, 24));                      /* the empty bar */
    fill(BAR_X + 4, 34, filled, 32, colour);                              /* the level */
    for (int percent = 0; percent <= 100; percent += 10)                  /* the scale */
        fill(BAR_X + 3 + INNER * percent / 100, 80, 2, percent % 50 ? 10 : 20, RGB(200, 200, 200));
}
