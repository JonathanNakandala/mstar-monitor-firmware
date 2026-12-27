/* Focus and keys. An action on one of our windows never reaches stock's "select", which saves a setting. */
#include "menu.h"
#ifdef CALSTORE
#define HOME_LAST_SUB 7u /* "3D LUT >" */
#endif

#define OTHERS_FIRST 280u
#define OTHERS_LAST 294u
#define ACTION_ENTER 0x2a7u
#define ACTION_BACK 0x2aau
#define ACTION_SELECT 0x2b2u
#define ACTION_POWER 0x2c5u
#define KEY(vk, action) ((uint32_t)(vk) | (uint32_t)(action) << 16)
#define OFF_ROW 424u /* stock's Smart HDR list: Off, Normal, Vivid */
#define NORMAL_ROW 427u
#define VIVID_ROW 430u

static uint32_t keys_entry[] = {KEY(0x0e, 0x2af), KEY(0x12, 0x2b0), KEY(0x24, ACTION_ENTER), KEY(0x11, ACTION_BACK),
                                KEY(0x0f, ACTION_POWER), 0};
static uint32_t keys_idle[] = {KEY(0x0e, 0x2af), KEY(0x12, 0x2b0), KEY(0x24, ACTION_SELECT), KEY(0x11, ACTION_BACK),
                               KEY(0x0f, ACTION_POWER), 0};
/* In a running pattern every button is "select", which stops it. */
static uint32_t keys_running[] = {KEY(0x43, ACTION_SELECT), KEY(0x0e, ACTION_SELECT), KEY(0x12, ACTION_SELECT),
                                  KEY(0x24, ACTION_SELECT), KEY(0x11, ACTION_SELECT), KEY(0x0f, ACTION_POWER), 0};

#define WINDOWS ((struct stock_zui_window *)stock_osd_tables[1].windows)

static uint32_t ours(uint32_t id) { return id > LIST && id < NEW_COUNT; }

static void set_keys(const uint32_t *keys) {
    if (ours(stock_focus_window))
        WINDOWS[stock_focus_window].key_map = keys;
}

void page_keys_idle(void) { set_keys(keys_idle); }

/* The rows of the screen: shown, in a ring, with their keys. */
static void rows_apply(void) {
    const uint32_t n = screen_rows();
    for (uint32_t i = 0; i < ROWS; i++) {
        uint16_t *nav = (uint16_t *)WINDOWS[ROW(i)].navigation; /* up, down, left, right */
        nav[0] = (uint16_t)ROW(i && i < n ? i - 1u : n - 1u);
        nav[1] = (uint16_t)ROW(i + 1u < n ? i + 1u : 0u);
        nav[2] = nav[3] = (uint16_t)ROW(i);
        WINDOWS[ROW(i)].key_map = keys_idle;
        stock_window_show(ROW(i), i < n);
    }
}

/* Our list is on screen exactly while the focus is on the Custom row or in the list; the stock sub lists of Others
 * are then off. */
void menu_sync(void) {
    static const uint16_t stock_lists[] = {296, 307};
    const uint32_t focus = stock_focus_window;
    WINDOWS[ENTRY_ROW].key_map = keys_entry;
    if (!ours(focus) && focus != ENTRY_ROW) {
        if (page_shown(LIST))
            stock_window_show(LIST, 0);
        return;
    }
    for (uint32_t i = 0; i < sizeof stock_lists / sizeof *stock_lists; i++)
        if (page_shown(stock_lists[i]))
            stock_window_show(stock_lists[i], 0);
    if (!page_shown(LIST)) {
        stock_window_show(LIST, 1);
        rows_apply();
    }
    stock_zui_invalidate_window(ENTRY_ROW);
}

void screen_show(uint32_t which, uint32_t row) {
    screen = which;
    stock_window_show(LIST, 0);
    stock_window_show(LIST, 1);
    rows_apply();
    stock_window_focus_set((uint16_t)ROW(row));
}

uint32_t orig_osd_main_menu_action_dispatcher(uint32_t action);

/* Choosing a stock Smart HDR entry drops our HDR mode, before stock commits and loads. */
static uint32_t to_stock(uint32_t action, uint32_t focus) {
    if (action == ACTION_SELECT && (focus == OFF_ROW || focus == NORMAL_ROW || focus == VIVID_ROW) && hdr_mode())
        hdr_mode_set(0);
    return orig_osd_main_menu_action_dispatcher(action);
}

/* Around the page 1 action executor. An unknown id only restarts the menu timer there. */
uint32_t page_action(uint32_t action) {
    if (!page_active() || !live())
        return orig_osd_main_menu_action_dispatcher(action);
    const uint32_t focus = stock_focus_window;
    if (page_mode != MODE_NONE && page_mode != MODE_SELFTEST && action != ACTION_POWER) {
        fw_osd_timer_reload();
        page_stop();
        return 1;
    }
    if (focus == ENTRY_ROW && (action == ACTION_ENTER || action == ACTION_SELECT)) {
        fw_osd_timer_reload();
        screen = SCREEN_HOME;
        stock_window_focus_set(ROW(0));
        menu_sync();
        screen_show(SCREEN_HOME, 0);
        return 1;
    }
    if (focus == ENTRY_ROW && action == ACTION_BACK) { /* what stock does for the last row of Others */
        stock_focus_window = OTHERS_LAST;
        const uint32_t result = orig_osd_main_menu_action_dispatcher(action);
        menu_sync();
        return result;
    }
    if (ours(focus) && action == ACTION_BACK) {
        fw_osd_timer_reload();
        if (screen == SCREEN_HOME) {
            stock_window_focus_set(ENTRY_ROW);
            menu_sync();
#ifdef SIGNAL_IN_STATUS
        } else if (screen == SCREEN_SIGNAL) { /* reached from Status in this build */
            screen_show(SCREEN_STATUS, STATUS_OPTIONS - 1u);
#endif
        } else if (screen == SCREEN_OPTIONS) {
            screen_show(SCREEN_STATUS, STATUS_OPTIONS);
#ifdef LIVECAL
        } else if (screen == SCREEN_MODES) {
            screen_show(SCREEN_HOME, H_HDR);
#endif
        } else {
            screen_show(SCREEN_HOME, screen == SCREEN_PATTERNS    ? H_PATTERNS
                                     : screen == SCREEN_STATUS    ? H_STATUS
                                     : screen == SCREEN_HDR       ? H_HDR_SCREEN
                                     : screen == SCREEN_BACKLIGHT ? H_BACKLIGHT
                                                                  : H_SIGNAL);
        }
        return 1;
    }
    if (ours(focus) && action == ACTION_SELECT) {
        fw_osd_timer_reload();
        row_select((focus - LIST - 1u) / 2u);
        if (page_mode != MODE_NONE && page_mode != MODE_SELFTEST)
            set_keys(keys_running);
        return 1;
    }
    const uint32_t result = to_stock(action, focus);
    if (action != ACTION_POWER && page_active())
        menu_sync();
    return result;
}
