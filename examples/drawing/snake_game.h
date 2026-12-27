/* The rules of the game in snake.c. Nothing here knows about the monitor, so it also compiles and is tested on a computer.
 * EMULATOR ONLY: see README.md. */
#ifndef SNAKE_GAME_H
#define SNAKE_GAME_H

#include <stdint.h>

#define COLUMNS 20
#define ROWS 14
#define CELLS (COLUMNS * ROWS)
#define START_LENGTH 3
#define NO_CELL 0xffffu

enum { UP, RIGHT_, DOWN, LEFT_ };            /* headings, clockwise; the underscores keep clear of draw.h's LEFT and RIGHT */
enum { READY, RUNNING, OVER };

/* A cell is row * COLUMNS + column. body is a ring: body[newest] is the head, the older cells lie before it. */
struct snake {
    uint16_t body[CELLS];
    uint16_t newest, length, food, eaten;
    uint8_t heading, state, turns, turn[2];  /* turns: how many presses wait, each step takes one */
    uint32_t steps;
};

/* What one step changed: the cells to paint again. NO_CELL: nothing. */
struct change { uint16_t head, neck, tail, food; };

/* The cell `back` places behind the head. */
static inline uint16_t snake_at(const struct snake *g, uint32_t back)
{
    return g->body[(g->newest + CELLS - back) % CELLS];
}

static inline int snake_on(const struct snake *g, uint16_t cell, uint32_t length)
{
    for (uint32_t i = 0; i < length; i++)
        if (snake_at(g, i) == cell)
            return 1;
    return 0;
}

/* A free cell, chosen by `number`: it counts through the free cells only, so the food is never on the snake. */
static inline uint16_t snake_free_cell(const struct snake *g, uint32_t number)
{
    uint8_t taken[CELLS];
    uint32_t free_cells = CELLS - g->length, pick;

    if (!free_cells)
        return NO_CELL;
    for (uint32_t i = 0; i < CELLS; i++)
        taken[i] = 0;
    for (uint32_t i = 0; i < g->length; i++)
        taken[snake_at(g, i)] = 1;
    pick = (number * 2654435761u >> 16) % free_cells; /* stirred, or numbers close together give cells close together */
    for (uint16_t cell = 0; cell < CELLS; cell++)
        if (!taken[cell] && !pick--)
            return cell;
    return NO_CELL;
}

static inline void snake_reset(struct snake *g, uint32_t number)
{
    g->newest = START_LENGTH - 1;
    g->length = START_LENGTH;
    g->eaten = 0;
    g->steps = 0;
    g->turns = 0;
    g->heading = RIGHT_;
    g->state = READY;
    for (int i = 0; i < START_LENGTH; i++)
        g->body[i] = (uint16_t)(ROWS / 2 * COLUMNS + 3 + i);
    g->food = snake_free_cell(g, number);
}

/* Left or right as the snake sees it. Two presses may wait; more are dropped. */
static inline void snake_turn(struct snake *g, int right)
{
    if (g->turns < 2)
        g->turn[g->turns++] = right ? 1 : 3;
}

/* One step. `number` chooses the next food. */
static inline struct change snake_step(struct snake *g, uint32_t number)
{
    struct change changed = {NO_CELL, NO_CELL, NO_CELL, NO_CELL};
    uint16_t head = snake_at(g, 0), next;
    int column = head % COLUMNS, row = head / COLUMNS, eats;

    if (g->state != RUNNING)
        return changed;
    g->steps++;
    if (g->turns) {
        g->heading = (uint8_t)((g->heading + g->turn[0]) & 3);
        g->turn[0] = g->turn[1];
        g->turns--;
    }
    column += g->heading == RIGHT_ ? 1 : g->heading == LEFT_ ? -1 : 0;
    row += g->heading == DOWN ? 1 : g->heading == UP ? -1 : 0;
    next = (uint16_t)(row * COLUMNS + column);
    eats = next == g->food;
    /* The tail moves out of its cell in the same step, unless the snake grows. */
    if (column < 0 || column >= COLUMNS || row < 0 || row >= ROWS || snake_on(g, next, g->length - !eats)) {
        g->state = OVER;
        return changed;
    }
    if (!eats)
        changed.tail = snake_at(g, g->length - 1u);
    g->newest = (uint16_t)((g->newest + 1) % CELLS);
    g->body[g->newest] = next;
    changed.neck = head;
    changed.head = next;
    if (eats) {
        g->length++;
        g->eaten++;
        g->food = changed.food = snake_free_cell(g, number);
        if (g->food == NO_CELL) /* the board is full */
            g->state = OVER;
    }
    return changed;
}

#endif
