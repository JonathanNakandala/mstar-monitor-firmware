/* The relocated page 1 tables with our windows, and the hooks that show, move and paint them. The tables come from the
 * application's allocator, once per start; every open of page 1 rebuilds them from stock. */
#include "menu.h"

#define PAGE1 stock_osd_tables[1]
#define TITLE 39u          /* the main menu's title window */
#define OTHERS_LIST 279u   /* the Others list */
#define OTHERS_FIRST 280u  /* its first row; 281 that row's label */
#define OTHERS_LAST 294u   /* its last row; 295 that row's label */
#define COLUMN 509         /* from the Others column to the column of its sub lists */
#define PITCH 55
#define OUR_WIDTH 375 /* the stock sub lists': the panel ends there */
#define GREY 0xff6e6e6eu
#define MSG_PAINT 0x1eu
#define TEXT_PLAIN 90u /* text record of a list row */
#define TEXT_TITLE 0u  /* text record of the title */
#define FIRMWARE 303u     /* the value of Others' Firmware row: stock's getter gives it the version, six characters */
#define TEXT_FIRMWARE 45u /* its text record */

#define AT_POSITIONS (NEW_COUNT * 20u)
#define AT_STYLES (AT_POSITIONS + NEW_COUNT * 12u)
#define AT_EXTRA (AT_STYLES + NEW_COUNT * 12u)

/* Navigation arrays, styles of the title and the wide text buffer: after the tables. */
struct extra {
    uint16_t nav[ROWS + 3u][4]; /* ours, the entry, and copies for Others' first and last row */
    uint16_t title_style[4];    /* the title's fill alone, without stock's placeholder string */
    uint16_t firmware_style[4]; /* the same for the Firmware value */
    uint16_t wide[40];
};

static uint32_t tables;
#define WINDOWS ((struct stock_zui_window *)tables)
#define POSITIONS ((struct stock_zui_position *)(tables + AT_POSITIONS))
#define STYLES ((struct stock_zui_style *)(tables + AT_STYLES))
#define EXTRA ((struct extra *)(tables + AT_EXTRA))

static const void *stock_positions, *stock_styles;

uint32_t menu_bytes(void) { return AT_EXTRA + sizeof(struct extra); }

void menu_setup(uint32_t block) {
    tables = block;
    stock_positions = stock_page_position_tables[1];
    stock_styles = stock_page_style_tables[1];
}

uint32_t page_active(void) { return tables && (uint32_t)stock_page_window_list == tables; }

uint32_t page_shown(uint32_t id) { return (stock_shown_window_bits[id >> 5] >> (id & 31u)) & 1u; }

/* Does a call on window `id` (which covers its subtree) reach stock window `target`? */
static uint32_t covers(uint32_t id, uint32_t target) {
    return id < STOCK_COUNT && id <= target && target <= POSITIONS[id].last_successor;
}

static void copy_words(void *to, const void *from, uint32_t bytes) {
    for (uint32_t i = 0; i < bytes / 4u; i++)
        ((uint32_t *)to)[i] = ((const uint32_t *)from)[i];
}

static void add_window(uint32_t id, uint32_t source, uint32_t parent, uint32_t last, int32_t dx, int32_t dy) {
    WINDOWS[id] = WINDOWS[source];
    WINDOWS[id].init_state &= (uint8_t)~1u; /* starts hidden */
    POSITIONS[id] = POSITIONS[source];
    POSITIONS[id].parent = (uint16_t)parent;
    POSITIONS[id].last_successor = (uint16_t)last;
    POSITIONS[id].x = (int16_t)(POSITIONS[id].x + dx);
    POSITIONS[id].y = (int16_t)(POSITIONS[id].y + dy);
    copy_words(&STYLES[id], &STYLES[source], 12);
}

/* A stock row's navigation array, copied so that stock's own stays as it was. */
static uint16_t *own_nav(uint32_t slot, uint32_t id) {
    uint16_t *nav = EXTRA->nav[slot];
    for (uint32_t i = 0; i < 4; i++)
        nav[i] = WINDOWS[id].navigation[i];
    WINDOWS[id].navigation = nav;
    return nav;
}

static void build(void) {
    copy_words(WINDOWS, stock_osd_window_records, STOCK_COUNT * 20u);
    copy_words(POSITIONS, stock_positions, STOCK_COUNT * 12u);
    copy_words(STYLES, stock_styles, STOCK_COUNT * 12u);

    add_window(ENTRY_ROW, OTHERS_LAST, OTHERS_LIST, ENTRY_LABEL, 0, PITCH);
    add_window(ENTRY_LABEL, OTHERS_LAST + 1, ENTRY_ROW, ENTRY_LABEL, 0, PITCH);
    add_window(LIST, OTHERS_LIST, POSITIONS[OTHERS_LIST].parent, NEW_COUNT - 1u, COLUMN, 0);
    for (uint32_t i = 0; i < ROWS; i++) {
        const int32_t dy = (int32_t)(i * PITCH);
        add_window(ROW(i), OTHERS_FIRST, LIST, LABEL(i), COLUMN, dy);
        add_window(LABEL(i), OTHERS_FIRST + 1, ROW(i), LABEL(i), COLUMN, dy);
        POSITIONS[ROW(i)].w = OUR_WIDTH;
        POSITIONS[LABEL(i)].w = (int16_t)(OUR_WIDTH - (POSITIONS[LABEL(i)].x - POSITIONS[ROW(i)].x));
        WINDOWS[ROW(i)].navigation = EXTRA->nav[i];
    }
    /* Others' ring: ... last stock row -> Custom -> first row, and back. */
    own_nav(ROWS + 1u, OTHERS_LAST)[1] = ENTRY_ROW;
    own_nav(ROWS + 2u, OTHERS_FIRST)[0] = ENTRY_ROW;
    uint16_t *nav = EXTRA->nav[ROWS];
    nav[0] = OTHERS_LAST;
    nav[1] = OTHERS_FIRST;
    nav[2] = nav[3] = ENTRY_ROW;
    WINDOWS[ENTRY_ROW].navigation = nav;

    /* The title becomes a window whose text we paint. */
    EXTRA->title_style[0] = *(const uint16_t *)STYLES[TITLE].normal;
    EXTRA->title_style[1] = EXTRA->title_style[2] = EXTRA->title_style[3] = 0;
    STYLES[TITLE].normal = STYLES[TITLE].focus = STYLES[TITLE].disabled = (const void *)EXTRA->title_style;
    WINDOWS[TITLE].cls = WINDOWS[OTHERS_FIRST + 1].cls;
    WINDOWS[TITLE].data = WINDOWS[OTHERS_FIRST + 1].data;
    /* So does the Firmware value. Stock draws its text in the normal state only, and so do we: that style alone. */
    EXTRA->firmware_style[0] = *(const uint16_t *)STYLES[FIRMWARE].normal;
    EXTRA->firmware_style[1] = EXTRA->firmware_style[2] = EXTRA->firmware_style[3] = 0;
    STYLES[FIRMWARE].normal = (const void *)EXTRA->firmware_style;

    PAGE1.windows = WINDOWS;
    PAGE1.window_count = NEW_COUNT;
    stock_page_position_tables[1] = POSITIONS;
    stock_page_style_tables[1] = STYLES;
}

/* After FE40 the next open is stock's. */
static void unbuild(void) {
    PAGE1.windows = stock_osd_window_records;
    PAGE1.window_count = STOCK_COUNT;
    stock_page_position_tables[1] = stock_positions;
    stock_page_style_tables[1] = stock_styles;
}

void orig_main_menu_open(void);

void page_open(void) {
    if (live()) {
        page_mode = MODE_NONE;
        screen = SCREEN_HOME;
        status_refresh();
        build();
    } else if (PAGE1.windows == WINDOWS) {
        unbuild();
    }
    orig_main_menu_open();
}

/* Each row by itself: the list window has no area of its own. */
void page_redraw(void) {
    stock_zui_invalidate_window(ENTRY_ROW);
    for (uint32_t i = 0; i < ROWS; i++)
        if (page_shown(ROW(i)))
            stock_zui_invalidate_window(ROW(i));
}

uint32_t orig_window_show(uint16_t id, uint8_t on);

uint32_t page_show(uint16_t id, uint8_t on) {
    const uint32_t result = orig_window_show(id, on);
    if (!page_active() || id >= STOCK_COUNT)
        return result;
    if (covers(id, OTHERS_LAST)) {
        orig_window_show(ENTRY_ROW, on);
        if (!on)
            orig_window_show(LIST, 0);
    } else if (page_shown(ENTRY_ROW)) {
        stock_zui_invalidate_window(ENTRY_ROW); /* stock repaints neighbours in other colours; so must this row */
    }
    return result;
}

uint32_t orig_window_move(uint16_t id, int16_t x, int16_t y);

uint32_t page_move(uint16_t id, int16_t x, int16_t y) {
    const uint32_t result = orig_window_move(id, x, y);
    if (!page_active() || id >= STOCK_COUNT)
        return result;
    if (covers(id, OTHERS_LAST))
        orig_window_move(ENTRY_ROW, stock_window_rects[OTHERS_LAST].x,
                         (int16_t)(stock_window_rects[OTHERS_LAST].y + PITCH));
    if (covers(id, OTHERS_FIRST))
        orig_window_move(LIST, (int16_t)(stock_window_rects[OTHERS_LIST].x + COLUMN),
                         stock_window_rects[OTHERS_LIST].y);
    return result;
}

static const uint16_t *widen(const char *text) {
    uint16_t *wide = EXTRA->wide;
    uint32_t i = 0;
    do
        wide[i] = (uint8_t)text[i];
    while (text[i++] && i < 39u);
    wide[39] = 0;
    return wide;
}

uint32_t orig_zui_state_text_win_proc(uint16_t id, const struct stock_zui_message *message);

/* The title and the label windows: stock paints the background, the text is added here. */
uint32_t page_paint(uint16_t id, const struct stock_zui_message *message) {
    const uint32_t result = orig_zui_state_text_win_proc(id, message);
    if ((id != TITLE && id != FIRMWARE && id < ENTRY_LABEL) || !page_active() || message->code != MSG_PAINT)
        return result;
    struct stock_osd_draw_context *dc = message->data;
    struct stock_osd_text_record record;
    char text[40];
    stock_text_record_load(id == TITLE ? TEXT_TITLE : id == FIRMWARE ? TEXT_FIRMWARE : TEXT_PLAIN, &record);
    if (id == TITLE) {
        row_text(TEXT_OF_TITLE, text);
    } else if (id == FIRMWARE) {
        if (dc->focused || dc->disabled)
            return result;
        row_text(TEXT_OF_FIRMWARE, text);
        record.argb = stock_text_colour_for_state(FIRMWARE, 0, record.argb);
    } else {
        const uint32_t row = id == ENTRY_LABEL ? ROWS : (id - LIST - 2u) / 2u;
        row_text(row, text);
        record.argb = stock_text_colour_for_state(OTHERS_FIRST + 1, dc->focused ? 1u : 0u, record.argb);
        if (row < ROWS && row_greyed(row) && !dc->focused)
            record.argb = GREY;
    }
    record.text = widen(text);
    stock_osd_draw_primitive(6, &record, dc, dc->clip);
    return result;
}
