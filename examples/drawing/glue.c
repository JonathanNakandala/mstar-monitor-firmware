/* Between the demos and Dell's program. A demo does not need to know what is in here.
 * EMULATOR ONLY. For the program M2T102 of the Dell UP2718Q.
 *
 * Dell's program draws like this: parts of the screen are marked as changed. The main loop then empties the marked parts in the
 * hidden buffer, lets every window there draw itself, and copies the marked parts to the screen. We join in at three places. At each
 * of them demo.py makes a call go to our function, and ours makes the call that was there. */
#include "draw.h"

/* Functions of the firmware that the stock header has without their parameters. demo.py gives the addresses. */
void stock_mark_changed(const box *part);
void stock_paint_if_changed(void);
void stock_menu_timer_restart(void);

#define PAGE_MENU 1u    /* the page of Dell's main menu */
#define UI_PICTURE 0x10 /* no menu is open */

/* Stands in for demo_tick() and demo_action() in a demo that has none. */
uint32_t glue_nothing(void) { return 0; }

volatile uint32_t demo_off; /* demo.py sets it to 1 before it takes the demo out: the area is then emptied */
static uint32_t shown;      /* the area is on the screen */
static uint32_t state_seen; /* what Dell's program was showing when we last looked */

static uint32_t menu_open(void)
{
    return stock_ui_page == PAGE_MENU && stock_page_window_list && stock_ui_state != UI_PICTURE;
}

/* Place 1, in the main loop: paint what has changed. */
void glue_paint(void)
{
    uint32_t wanted = menu_open() && !demo_off;

    /* Between the row of shortcuts and the menu Dell's program empties the screen, so every change of its state asks for our area. */
    if (menu_open() && (wanted != shown || state_seen != stock_ui_state))
        stock_mark_changed(&demo_area);
    state_seen = stock_ui_state;
    shown = wanted;
    if (shown)
        demo_tick(stock_tick_ms);
    stock_paint_if_changed();
}

/* Place 2, inside that: all windows have drawn themselves, nothing is copied to the screen yet. */
uint32_t glue_painted(uint32_t unused)
{
    if (shown)
        demo_draw();
    return stock_osd_swap_buffers(unused);
}

/* Place 3: a button was pressed and Dell's program knows what it means for the menu. */
uint32_t glue_action(uint32_t action)
{
    if (shown && demo_action(action)) {
        stock_menu_timer_restart(); /* or the menu closes although somebody is using it */
        return 1;
    }
    return stock_osd_main_menu_action_dispatcher(action);
}

/* The part of a rectangle that lies in the area, on the screen. 0: nothing is left of it. */
static uint32_t cut(box *out, int x, int y, int w, int h)
{
    int right = x + w, bottom = y + h;

    if (x < 0)
        x = 0;
    if (y < 0)
        y = 0;
    if (right > demo_area.w)
        right = demo_area.w;
    if (bottom > demo_area.h)
        bottom = demo_area.h;
    out->x = (int16_t)(demo_area.x + x);
    out->y = (int16_t)(demo_area.y + y);
    out->w = (int16_t)(right - x);
    out->h = (int16_t)(bottom - y);
    return right > x && bottom > y;
}

void request(uint32_t kind, const void *record, int x, int y, int w, int h)
{
    /* The hidden buffer, not see-through, as Dell's program starts its own painting. */
    struct stock_osd_draw_context context = *(const struct stock_osd_draw_context *)stock_osd_begin_paint();
    box part;

    if (!cut(&part, x, y, w, h))
        return;
    context._pad0 = 0xff;
    context.clip = &part;
    context.focused = context.disabled = 0;
    stock_osd_draw_primitive(kind, record, &context, &part);
}

void fill(int x, int y, int w, int h, uint32_t colour)
{
    const uint32_t record[3] = {colour, colour, 1}; /* from, to, style: 1 is plain */

    request(2, record, x, y, w, h);
}

void text(int x, int y, int w, int h, uint32_t colour, int align, const uint16_t *words)
{
    struct stock_osd_text_record record;

    stock_text_record_load(90, &record); /* how Dell writes a row of a list: font, gap between letters, one line */
    record.text = words;
    record.argb = colour;
    record.attr[0] = (uint8_t)align;
    request(6, &record, x, y, w, h);
}

void redraw(int x, int y, int w, int h)
{
    box part;

    if (cut(&part, x, y, w, h))
        stock_mark_changed(&part);
}
