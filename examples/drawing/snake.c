/* A game of Snake: Up turns left, Down turns right, as the snake sees it. Only the cells that changed are painted.
 * EMULATOR ONLY: see README.md. The rules are in snake_game.h, snake_play.py lets it play itself. */
#include "draw.h"
#include "snake_game.h"

#define CELL 48
#define WALL 8
#define HEADER 64
#define BOARD_W (COLUMNS * CELL)
#define BOARD_H (ROWS * CELL)
#define STEP_MS 250 /* four steps a second: in the emulator a button is seen about that often */
#define AWAY_MS 500 /* longer without a tick than this: the menu was closed. The firmware's own painting can take 200 ms */

const box demo_area = {800, 560, BOARD_W + 2 * WALL, HEADER + BOARD_H + 2 * WALL};

#define PAPER RGB(16, 24, 40)
#define WALLS RGB(112, 128, 168)
#define FIELD RGB(32, 48, 48)
#define BODY RGB(80, 200, 96)
#define HEAD RGB(184, 248, 112)
#define EYE RGB(0, 0, 0)
#define FOOD RGB(248, 96, 72)
#define WHITE RGB(248, 248, 248)
#define YELLOW RGB(248, 208, 64)

void stock_menu_timer_restart(void); /* as in glue.c: keeps the menu, and so the game, on the screen */

struct snake game; /* snake_play.py reads it; only the buttons and the clock change it */

/* The box around everything asked for since the last picture: left, top, right, bottom. Empty while right is 0.
 * The firmware may join parts it was asked to repaint and empty more than each of them. It never empties more than the
 * box around them all, so demo_draw() paints all of that box, and nothing else. */
static int left, top, right, bottom;
static uint32_t seen, last, state_seen, started;

static void cell_place(uint16_t cell, int *x, int *y)
{
    *x = WALL + cell % COLUMNS * CELL;
    *y = HEADER + WALL + cell / COLUMNS * CELL;
}

/* redraw(), and the box grows. */
static void ask(int x, int y, int w, int h)
{
    if (!right || x < left)
        left = x;
    if (!right || y < top)
        top = y;
    if (x + w > right)
        right = x + w;
    if (y + h > bottom)
        bottom = y + h;
    redraw(x, y, w, h);
}

static void redraw_cell(uint16_t cell)
{
    int x, y;

    cell_place(cell, &x, &y);
    ask(x, y, CELL, CELL);
}

static void redraw_all(void)
{
    ask(0, 0, demo_area.w, demo_area.h);
}

static void step(uint32_t ms)
{
    const struct change changed = snake_step(&game, ms);

    if (game.state == OVER) {
        redraw_all();
        return;
    }
    stock_menu_timer_restart();
    redraw_cell(changed.neck); /* the old head is body now */
    redraw_cell(changed.head);
    if (changed.tail != NO_CELL && changed.tail != changed.head)
        redraw_cell(changed.tail);
    if (changed.food != NO_CELL) {
        redraw_cell(changed.food);
        ask(0, 0, demo_area.w, HEADER);
    }
}

void demo_tick(uint32_t ms)
{
    if (!started) {
        started = 1;
        snake_reset(&game, ms);
        last = seen = ms;
    }
    /* The menu was away, or changed its page: it may have emptied our part, so everything is painted again. */
    if (ms - seen > AWAY_MS || state_seen != stock_ui_state) {
        redraw_all();
        last = ms;
    }
    seen = ms;
    state_seen = stock_ui_state;
    if (game.state != RUNNING) {
        last = ms;
    } else if (ms - last >= STEP_MS) {
        last = ms; /* a late step does not make the next one come early: there must be time for a button */
        step(ms);
    }
}

uint32_t demo_action(uint32_t action)
{
    if (action != ACTION_UP && action != ACTION_DOWN)
        return 0;
    if (game.state == OVER) { /* a new game, which waits for the next press */
        snake_reset(&game, stock_tick_ms);
        redraw_all();
        return 1;
    }
    if (game.state == READY) {
        game.state = RUNNING;
        last = stock_tick_ms;
        ask(0, 0, demo_area.w, HEADER); /* takes the words "Turn to begin" away */
    }
    snake_turn(&game, action == ACTION_DOWN);
    return 1;
}

/* What stands on a cell, if the cell lies in the part that is being painted. */
static void draw_cell(uint16_t cell, int x0, int y0, int x1, int y1)
{
    int x, y;

    cell_place(cell, &x, &y);
    if (x >= x1 || y >= y1 || x + CELL <= x0 || y + CELL <= y0)
        return;
    if (cell == game.food) {
        fill(x + 14, y + 8, CELL - 28, CELL - 16, FOOD);
        fill(x + 8, y + 14, CELL - 16, CELL - 28, FOOD);
        fill(x + 10, y + 10, CELL - 20, CELL - 20, FOOD);
    } else if (cell == snake_at(&game, 0)) {
        int across = game.heading == RIGHT_ || game.heading == LEFT_;
        int ahead = game.heading == RIGHT_ || game.heading == DOWN ? 28 : 12;

        fill(x + 2, y + 2, CELL - 4, CELL - 4, HEAD);
        fill(x + (across ? ahead : 12), y + (across ? 12 : ahead), 8, 8, EYE);
        fill(x + (across ? ahead : 28), y + (across ? 28 : ahead), 8, 8, EYE);
    } else {
        fill(x + 3, y + 3, CELL - 6, CELL - 6, BODY);
    }
}

/* A word and a number. There is no printf in here. */
static void number(uint16_t *out, const uint16_t *words, uint32_t value)
{
    uint16_t digits[10];
    int n = 0;

    while (*words)
        *out++ = *words++;
    do
        digits[n++] = (uint16_t)('0' + value % 10);
    while (value /= 10);
    while (n)
        *out++ = digits[--n];
    *out = 0;
}

static void draw_header(void)
{
    uint16_t line[24];

    fill(0, 0, demo_area.w, HEADER, PAPER);
    number(line, u"Bites: ", game.eaten);
    text(24, 0, 240, HEADER, YELLOW, LEFT, line);
    number(line, u"Length: ", game.length);
    text(demo_area.w - 264, 0, 240, HEADER, WHITE, RIGHT, line);
}

void demo_draw(void)
{
    int board_right = WALL + BOARD_W, board_bottom = HEADER + WALL + BOARD_H;

    if (!right) /* nothing of ours was emptied */
        return;
    if (top < HEADER)
        draw_header();
    if (left < WALL || top < HEADER + WALL || right > board_right || bottom > board_bottom) {
        fill(0, HEADER, demo_area.w, WALL, WALLS);
        fill(0, board_bottom, demo_area.w, WALL, WALLS);
        fill(0, HEADER, WALL, demo_area.h - HEADER, WALLS);
        fill(board_right, HEADER, WALL, demo_area.h - HEADER, WALLS);
    }
    /* The part of the board that the box covers: its ground in one piece, then what stands there. */
    {
        int x0 = left > WALL ? left : WALL, y0 = top > HEADER + WALL ? top : HEADER + WALL;
        int x1 = right < board_right ? right : board_right, y1 = bottom < board_bottom ? bottom : board_bottom;

        if (x1 > x0 && y1 > y0) {
            fill(x0, y0, x1 - x0, y1 - y0, FIELD);
            for (uint32_t i = 0; i < game.length; i++)
                draw_cell(snake_at(&game, i), x0, y0, x1, y1);
            if (game.food != NO_CELL)
                draw_cell(game.food, x0, y0, x1, y1);
        }
    }
    if (game.state == READY)
        text(280, 0, demo_area.w - 560, HEADER, WHITE, CENTRE, u"Turn to begin");
    if (game.state == OVER) {
        int y = HEADER + demo_area.h / 2 - 130;

        fill(208, y, demo_area.w - 416, 160, PAPER);
        text(208, y + 24, demo_area.w - 416, 50, YELLOW, CENTRE, u"The end");
        text(208, y + 86, demo_area.w - 416, 50, WHITE, CENTRE, u"Turn to begin again");
    }
    right = bottom = 0;
}
