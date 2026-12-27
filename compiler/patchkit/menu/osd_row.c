/* patchkit menu helper, see osd_row.h.
 *
 * Every open of page 1 rebuilds a copy of the three page tables, with two more windows (row, label), in a block taken
 * from the application's own heap at the first open, and points the page at the copy. The new ids lie outside every parent's id range, so show, hide, move, label and the
 * key actions are forwarded to them by the hooks here. */
#include "osd_row.h"
#include "stock_up2718q.h"

/* Stock page 1 (all read-only for us, except the navigation arrays of the rows). */
#define STOCK_COUNT 1221u
#define STOCK_WINDOWS ((uint32_t)stock_osd_window_records)
#define STOCK_POSITIONS ((uint32_t)stock_main_page_positions)
#define STOCK_STYLES ((uint32_t)stock_main_page_styles)
#define PAGE1 stock_osd_tables[1]

/* One block from the application's malloc, taken at the first open and kept until power off. The page's window list
 * pointer (image data, reloaded at every boot) says where it is. */
#define AT_POSITIONS (NEW_COUNT * 20u)
#define AT_STYLES (AT_POSITIONS + NEW_COUNT * 12u)
#define AT_NAV (AT_STYLES + NEW_COUNT * 12u)
#define AT_WORD (AT_NAV + 8u)
#define BLOCK_BYTES (AT_WORD + 4u)
#define NEW_WINDOWS ((uint32_t)PAGE1.windows)
#define NEW_POSITIONS (NEW_WINDOWS + AT_POSITIONS)
#define NEW_STYLES (NEW_WINDOWS + AT_STYLES)
#define NEW_NAV (NEW_WINDOWS + AT_NAV)
#define WORD (NEW_WINDOWS + AT_WORD)

#define ROW_ID STOCK_COUNT
#define LABEL_ID (STOCK_COUNT + 1u)
#define NEW_COUNT (STOCK_COUNT + 2u)
#define NO_WINDOW 0xffffu

#define MSG_PAINT 0x1eu
#define ACTION_BACK 0x2aau
#define ACTION_SELECT 0x2b2u
#define LABEL_TEXT_STYLE 54u           /* text record of the "Reset Display" label: font and colour */

#define U32(at) (*(volatile uint32_t *)(at))
#define WINDOWS ((struct stock_zui_window *)NEW_WINDOWS)
#define POSITIONS ((struct stock_zui_position *)NEW_POSITIONS)

static int active(void) { return NEW_WINDOWS != STOCK_WINDOWS && (uint32_t)stock_page_window_list == NEW_WINDOWS; }

/* Does a call on window `id` (which covers its subtree) reach window `target`? */
static int covers(uint32_t id, uint32_t target) {
    return id < NEW_COUNT && id <= target && target <= POSITIONS[id].last_successor;
}

static void follow_last_row(void) {
    const struct stock_osd_rect *at = &stock_window_rects[osd_row.last_row];
    stock_window_move(ROW_ID, at->x, (int16_t)(at->y + osd_row.pitch));
}

static void copy_words(uint32_t to, uint32_t from, uint32_t bytes) {
    for (uint32_t i = 0; i < bytes; i += 4)
        U32(to + i) = U32(from + i);
}

static void add_window(uint32_t id, uint32_t source, uint32_t parent, int16_t dy) {
    struct stock_zui_window *w = &WINDOWS[id];
    *w = WINDOWS[source];
    w->init_state &= (uint8_t)~1u; /* starts hidden: the page's initial hide does not reach ids above the stock count */
    struct stock_zui_position p = POSITIONS[source];
    p.parent = (uint16_t)parent;
    p.y = (int16_t)(p.y + dy);
    p.last_successor = (uint16_t)(id == ROW_ID ? LABEL_ID : id);
    POSITIONS[id] = p;
}

static void set_style(uint32_t id, uint32_t source) { copy_words(NEW_STYLES + 12 * id, STOCK_STYLES + 12 * source, 12); }

/* Before the page 1 opener. It rebuilds from the stock tables every time, so it can run any number of times. */
void osd_row_open(void) {
    if (NEW_WINDOWS == STOCK_WINDOWS) {
        const uint32_t block = (uint32_t)stock_heap_alloc(BLOCK_BYTES);
        if (block == 0)
            return; /* the menu stays stock */
        U32(block + AT_WORD) = 0;
        PAGE1.windows = (const struct stock_zui_window *)block;
    }
    copy_words(NEW_WINDOWS, STOCK_WINDOWS, STOCK_COUNT * 20u);
    copy_words(NEW_POSITIONS, STOCK_POSITIONS, STOCK_COUNT * 12u);
    copy_words(NEW_STYLES, STOCK_STYLES, STOCK_COUNT * 12u);
    add_window(ROW_ID, osd_row.last_row, osd_row.list, osd_row.pitch);
    add_window(LABEL_ID, osd_row.last_label, ROW_ID, osd_row.pitch);
    set_style(ROW_ID, osd_row.last_row);
    set_style(LABEL_ID, osd_row.last_row); /* fills only: no static text under ours */

    /* Ring: last -> new -> first, and back. 4 x u16: up, down, left, right. */
    uint16_t *nav = (uint16_t *)NEW_NAV;
    nav[0] = osd_row.last_row;
    nav[1] = osd_row.first_row;
    nav[2] = nav[3] = ROW_ID;
    WINDOWS[ROW_ID].navigation = nav;
    WINDOWS[ROW_ID].key_map = stock_select_row_button_map;
    WINDOWS[osd_row.last_row].navigation[1] = ROW_ID;
    WINDOWS[osd_row.first_row].navigation[0] = ROW_ID;

    PAGE1.window_count = NEW_COUNT;
    stock_page_position_tables[1] = (const struct stock_zui_position *)NEW_POSITIONS;
    stock_page_style_tables[1] = (const struct stock_zui_style *)NEW_STYLES;
}

static int shown(uint32_t id) {
    const uint32_t *bits = stock_shown_window_bits;
    return (bits[id >> 5] >> (id & 31u)) & 1u;
}

/* After ShowWindow: whatever happens to the last row happens to the new one (that covers the row itself, the list and
 * its parents). Any other call, such as a submenu opening or closing, changes what stock repaints and in which colour;
 * the new row lies outside that area, so it is invalidated too. */
uint32_t osd_row_shown(uint32_t result, uint32_t id, uint32_t on) {
    if (active() && covers(id & 0xffffu, osd_row.last_row)) {
        if (on & 0xffu)
            follow_last_row();
        stock_window_show(ROW_ID, (uint8_t)on);
    } else if (active() && shown(ROW_ID)) {
        stock_zui_invalidate_window(ROW_ID);
    }
    return result;
}

/* After MoveWindow: the layout code moves a parent of the list, so the new row follows the last row. */
uint32_t osd_row_moved(uint32_t result, uint32_t id, uint32_t x, uint32_t y) {
    (void)x;
    (void)y;
    if (active() && covers(id & 0xffffu, osd_row.last_row))
        follow_last_row();
    return result;
}

/* After the label window class proc: the background is drawn by stock code, the text here, as stock does for dynamic
 * text. Stock asks the page for a colour per window (with a submenu open the other rows' text gets the background
 * colour), so we ask for the last row's label. The entry of the draw primitive is called so that hooks on it see the
 * draw. */
uint32_t osd_row_paint(uint32_t result, uint32_t id, const uint32_t *message) {
    if ((id & 0xffffu) != LABEL_ID || !active() || message[1] != MSG_PAINT)
        return result;
    struct stock_osd_draw_context *dc = (struct stock_osd_draw_context *)message[2];
    struct stock_osd_text_record record;
    stock_text_record_load(LABEL_TEXT_STYLE, &record);
    record.text = osd_row_text();
    const uint32_t state = dc->disabled ? 2u : dc->focused ? 1u : 0u; /* disabled, focused, normal */
    record.argb = stock_text_colour_for_state(osd_row.last_label, state, record.argb);
    stock_osd_draw_primitive(6, &record, dc, dc->clip);
    return result;
}

uint32_t orig_osd_main_menu_action_dispatcher(uint32_t action);

/* Around the page 1 action executor. Up and down need nothing: stock follows the ring. */
uint32_t osd_row_action(uint32_t action) {
    if (!active() || stock_focus_window != ROW_ID)
        return orig_osd_main_menu_action_dispatcher(action);
    if (action == ACTION_BACK) {
        /* Do what stock does for the last row, then repaint our row without the highlight. */
        stock_focus_window = osd_row.last_row;
        uint32_t result = orig_osd_main_menu_action_dispatcher(action);
        stock_zui_invalidate_window(ROW_ID);
        return result;
    }
    uint32_t result = orig_osd_main_menu_action_dispatcher(action); /* 0x2b2 on an unknown id: the menu timer only */
    if (action != ACTION_SELECT)
        return result;
    osd_row_select();
    stock_zui_invalidate_window(LABEL_ID);
    return 1;
}

uint32_t *osd_row_word(void) { return (uint32_t *)WORD; }
