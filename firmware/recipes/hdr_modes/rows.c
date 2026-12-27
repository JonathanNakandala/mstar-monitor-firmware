/* Two rows "Calibrated" and "Reference" under Off / Normal / Vivid in Display > Smart HDR, each with a radio mark.
 * Derived from compiler/patchkit/menu/osd_row.c (which does one row without a mark). Every open of page 1 rebuilds a copy of
 * the three page tables with six more windows in our block; show, move, paint, mark and the keys are forwarded here.
 *
 * Selecting one of our rows selects the choice and lets stock commit "Normal", so Smart HDR is on and Normal underneath.
 * Selecting Off, Normal or Vivid drops the choice. */
#include "modes.h"

#define LIST 423u /* the Smart HDR list */
#define OFF_ROW 424u
#define NORMAL_ROW 427u
#define NORMAL_MARK 429u
#define VIVID_ROW 430u /* last stock row: the one cloned */
#define PITCH 55
#define TEXT_PROC_LABEL 187u /* a label drawn by zui_state_text_win_proc ("Reset Display") */

#define MSG_PAINT 0x1eu
#define ACTION_BACK 0x2aau
#define ACTION_SELECT 0x2b2u
#define LABEL_TEXT_STYLE 54u
/* bitmap codes of the radio marks (stock Vivid's case in 0x288643) */
#define MARK_ON_FOCUS 0x1cu
#define MARK_ON 0x1du
#define MARK_OFF_FOCUS 0x5eu
#define MARK_OFF 0x14u

#define BASE_ID ((uint32_t)PAGE1.windows)
#define WINDOWS ((struct stock_zui_window *)BASE_ID)
#define POSITIONS ((struct stock_zui_position *)(BASE_ID + AT_POSITIONS))
#define STYLES (BASE_ID + AT_STYLES)
#define NAV(i) ((uint16_t *)(BASE_ID + AT_NAV) + 4u * (i))

static const uint16_t text_calibrated[] = {'C', 'a', 'l', 'i', 'b', 'r', 'a', 't', 'e', 'd', 0};
static const uint16_t text_reference[] = {'R', 'e', 'f', 'e', 'r', 'e', 'n', 'c', 'e', 0};

static uint32_t active(void) { return state_get() && (uint32_t)stock_page_window_list == BASE_ID; }

static uint32_t shown(uint32_t id) { return (stock_shown_window_bits[id >> 5] >> (id & 31u)) & 1u; }

static uint32_t covers(uint32_t id, uint32_t target) {
    return id < STOCK_COUNT && id <= target && target <= POSITIONS[id].last_successor;
}

static uint32_t our_row(uint32_t id) { /* 1 + row index, 0 if not one of our rows */
    for (uint32_t i = 0; i < NEW_ROWS; i++)
        if (id == ROW(i))
            return i + 1;
    return 0;
}

static void repaint(void) {
    for (uint32_t i = 0; i < NEW_ROWS; i++)
        if (shown(ROW(i)))
            stock_zui_invalidate_window(ROW(i));
}

static void copy_words(uint32_t to, uint32_t from, uint32_t bytes) {
    for (uint32_t i = 0; i < bytes; i += 4)
        *(volatile uint32_t *)(to + i) = *(volatile const uint32_t *)(from + i);
}

static void add_window(uint32_t id, uint32_t source, uint32_t parent, uint32_t last, int16_t dy) {
    WINDOWS[id] = WINDOWS[source];
    WINDOWS[id].init_state &= (uint8_t)~1u; /* starts hidden */
    struct stock_zui_position p = POSITIONS[source];
    p.parent = (uint16_t)parent;
    p.y = (int16_t)(p.y + dy);
    p.last_successor = (uint16_t)last;
    POSITIONS[id] = p;
    copy_words(STYLES + 12 * id, (uint32_t)stock_main_page_styles + 12 * source, 12);
}

/* Before the page 1 opener. */
void rows_open(void) {
    if (!state_ensure())
        return; /* the menu stays stock */
    copy_words(BASE_ID, (uint32_t)stock_osd_window_records, STOCK_COUNT * 20u);
    copy_words(BASE_ID + AT_POSITIONS, (uint32_t)stock_main_page_positions, STOCK_COUNT * 12u);
    copy_words(STYLES, (uint32_t)stock_main_page_styles, STOCK_COUNT * 12u);
    for (uint32_t i = 0; i < NEW_ROWS; i++) {
        const int16_t dy = (int16_t)(PITCH * (i + 1));
        add_window(ROW(i), VIVID_ROW, LIST, MARK(i), dy);
        add_window(LABEL(i), VIVID_ROW + 1, ROW(i), LABEL(i), dy);
        add_window(MARK(i), VIVID_ROW + 2, ROW(i), MARK(i), dy);
        WINDOWS[LABEL(i)].cls = WINDOWS[TEXT_PROC_LABEL].cls; /* Vivid's label draws a fixed string; this one asks */
        WINDOWS[LABEL(i)].data = WINDOWS[TEXT_PROC_LABEL].data;
        copy_words(STYLES + 12 * LABEL(i), STYLES + 12 * ROW(i), 12); /* fills only: no stock text under ours */
        uint16_t *nav = NAV(i); /* up, down, left, right */
        nav[0] = (uint16_t)(i ? ROW(i - 1) : VIVID_ROW);
        nav[1] = (uint16_t)(i + 1 < NEW_ROWS ? ROW(i + 1) : OFF_ROW);
        nav[2] = nav[3] = (uint16_t)ROW(i);
        WINDOWS[ROW(i)].navigation = nav;
        WINDOWS[ROW(i)].key_map = stock_select_row_button_map;
    }
    WINDOWS[VIVID_ROW].navigation[1] = ROW(0);
    WINDOWS[OFF_ROW].navigation[0] = ROW(NEW_ROWS - 1);
    PAGE1.window_count = NEW_COUNT;
    stock_page_position_tables[1] = (const struct stock_zui_position *)(BASE_ID + AT_POSITIONS);
    stock_page_style_tables[1] = (const struct stock_zui_style *)STYLES;
}

static void follow_vivid(void) {
    const struct stock_osd_rect *at = &stock_window_rects[VIVID_ROW];
    for (uint32_t i = 0; i < NEW_ROWS; i++)
        stock_window_move(ROW(i), at->x, (int16_t)(at->y + PITCH * (i + 1)));
}

uint32_t rows_shown(uint32_t result, uint32_t id, uint32_t on) {
    if (!active())
        return result;
    if (covers(id & 0xffffu, VIVID_ROW)) {
        if (on & 0xffu)
            follow_vivid();
        for (uint32_t i = 0; i < NEW_ROWS; i++)
            stock_window_show(ROW(i), (uint8_t)on);
    } else {
        repaint(); /* stock repaints neighbours in other colours; so must these rows */
    }
    return result;
}

uint32_t rows_moved(uint32_t result, uint32_t id, uint32_t x, uint32_t y) {
    (void)x;
    (void)y;
    if (active() && covers(id & 0xffffu, VIVID_ROW))
        follow_vivid();
    return result;
}

uint32_t rows_paint(uint32_t result, uint32_t id, const uint32_t *message) {
    const uint32_t w = id & 0xffffu;
    for (uint32_t i = 0; i < NEW_ROWS; i++) {
        if (w != LABEL(i) || message[1] != MSG_PAINT || !active())
            continue;
        struct stock_osd_draw_context *dc = (struct stock_osd_draw_context *)message[2];
        struct stock_osd_text_record record;
        stock_text_record_load(LABEL_TEXT_STYLE, &record);
        record.text = i ? text_reference : text_calibrated;
        const uint32_t look = dc->disabled ? 2u : dc->focused ? 1u : 0u;
        record.argb = stock_text_colour_for_state(VIVID_ROW + 1, look, record.argb);
        stock_osd_draw_primitive(6, &record, dc, dc->clip);
    }
    return result;
}

uint32_t orig_fn_288643(uint32_t id, uint32_t second);

/* Around the page 1 radio mark getter: ours, and Normal's, which is off while a choice stands on top of it. */
uint32_t rows_mark(uint32_t id, uint32_t second) {
    const uint32_t w = id & 0xffffu, mode = modes_selected(), focus = stock_focus_window;
    if (w == NORMAL_MARK && mode)
        return focus == NORMAL_ROW ? MARK_OFF_FOCUS : MARK_OFF;
    for (uint32_t i = 0; i < NEW_ROWS; i++)
        if (w == MARK(i)) {
            if (mode == i + 1)
                return focus == ROW(i) ? MARK_ON_FOCUS : MARK_ON;
            return focus == ROW(i) ? MARK_OFF_FOCUS : MARK_OFF;
        }
    return orig_fn_288643(id, second);
}

uint32_t orig_osd_main_menu_action_dispatcher(uint32_t action);

/* Around the page 1 action executor. */
uint32_t rows_action(uint32_t action) {
    if (!active())
        return orig_osd_main_menu_action_dispatcher(action);
    const uint32_t focus = stock_focus_window, row = our_row(focus);
    if (!row) {
        if (action == ACTION_SELECT && (focus == OFF_ROW || focus == NORMAL_ROW || focus == VIVID_ROW))
            modes_select(MODE_STOCK); /* first: stock's commit then loads with it */
        const uint32_t result = orig_osd_main_menu_action_dispatcher(action);
        repaint();
        return result;
    }
    if (action == ACTION_BACK) { /* what stock does for the last stock row */
        stock_focus_window = VIVID_ROW;
        const uint32_t result = orig_osd_main_menu_action_dispatcher(action);
        repaint();
        return result;
    }
    const uint32_t result = orig_osd_main_menu_action_dispatcher(action); /* an unknown id: the menu timer only */
    if (action != ACTION_SELECT)
        return result;
    modes_select(row);
    stock_focus_window = NORMAL_ROW; /* stock commits "Normal" */
    orig_osd_main_menu_action_dispatcher(action);
    if (stock_focus_window == NORMAL_ROW)
        stock_focus_window = (uint16_t)focus;
    repaint(); /* stock closes the menu after a Smart HDR choice; nothing is left to paint then */
    return 1;
}
