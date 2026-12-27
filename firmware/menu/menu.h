/* The menu part: a ninth row "Custom" in Others with our own list (menu.c), its screens (screens.c) and keys (keys.c). */
#ifndef CUSTOMMENU_MENU_H
#define CUSTOMMENU_MENU_H

#include "block.h"

/* Page 1 windows: stock count, then ours. */
#define STOCK_COUNT 1221u
#define ENTRY_ROW 1221u
#define ENTRY_LABEL 1222u
#define LIST 1223u
#define ROWS 9u
#define ROW(i) (LIST + 1u + 2u * (i))
#define LABEL(i) (ROW(i) + 1u)
#define NEW_COUNT (LIST + 1u + 2u * ROWS)

/* Our build number, here and nowhere else: the title reads "Custom FW v1" and the Firmware row of Others "M2T102 C1".
 * The live build has its own, so that the row tells the two apart. If you change the code, change the number. */
#ifdef LIVECAL
#define CUSTOM_VERSION "4"
#else
#define CUSTOM_VERSION "1"
#endif
/* row_text beyond the list's rows: ROWS is the entry in Others. */
#define TEXT_OF_TITLE (ROWS + 1u)
#define TEXT_OF_FIRMWARE (ROWS + 2u)
/* The application's own version text, six characters without an end (stock's `CC` reply and Firmware row read it). */
extern const char fw_version_text[6];

enum { SCREEN_HOME, SCREEN_PATTERNS, SCREEN_STATUS, SCREEN_SIGNAL, SCREEN_CAL, SCREEN_HDR, SCREEN_BACKLIGHT, SCREEN_DEV,
       SCREEN_OPTIONS,
#ifdef LIVECAL
       SCREEN_MODES, /* the HDR modes, one row each: OK takes that one and passes through no other */
#endif
       SCREENS };
/* "Fixes and options >" is the last row of Status, "Signal >" the one before where Status has it. */
#ifdef LIVECAL /* one more: the hours */
#define STATUS_OPTIONS 8u
#elif defined(CALSTORE) || defined(DEVLOAD)
#define STATUS_OPTIONS 7u
#else
#define STATUS_OPTIONS 6u
#endif
/* The calibrated and developer builds put their own screen where "Signal >" is; Signal then moves into Status. */
#if defined(CALSTORE) || defined(DEVLOAD)
#define SIGNAL_IN_STATUS 1
#endif
/* The home screen's rows. */
enum { H_MASTER, H_HDR, H_HDR_SCREEN, H_BACKLIGHT, H_LATENCY, H_PATTERNS, H_STATUS, H_SIGNAL, H_BACK };
/* The pattern screen's rows (patterns.c). */
enum { AT_WHITE, AT_WINDOW, AT_CYCLE, AT_SELFTEST };
enum { MODE_NONE, MODE_WHITE, MODE_WINDOW, MODE_CYCLE, MODE_SELFTEST };

/* Stock routines by run-time address (build_custom.py), beyond the generated header. */
extern uint32_t fw_get_tick(void);
extern uint32_t fw_eeprom_read(uint32_t offset, void *into, uint32_t length);
extern void fw_pattern_full(uint32_t on);
extern void fw_pattern_window(uint32_t on, uint32_t x_percent, uint32_t y_percent);
extern void fw_pattern_colour(uint32_t index);
extern void fw_osd_timer_reload(void);
extern uint32_t fw_scaler_read(uint32_t reg); /* byte; bits 24.. select the sub-bank */
extern void fw_scaler_write(uint32_t reg, uint32_t value);
extern uint32_t fw_ui_event(uint32_t event);

#ifdef LIVECAL
#define HEAT_FALLBACK (*(volatile const uint8_t *)0x0046bb8eu) /* stock's thermal fallback: dimming off, brightness 75 */
#endif
extern uint32_t page_mode, screen;
extern uint32_t master_on, start_flags;

uint32_t page_active(void);
uint32_t page_shown(uint32_t id);
void page_redraw(void);
void page_start(uint32_t row);
void page_stop(void);
void page_keys_idle(void);
void page_tick(void);

void menu_setup(uint32_t tables); /* once: the block for the relocated tables */
void menu_sync(void);             /* our list follows the focus */
void screen_show(uint32_t which, uint32_t row);
uint32_t screen_rows(void);
void row_text(uint32_t row, char *out);
uint32_t row_greyed(uint32_t row);
void row_select(uint32_t row);
void status_refresh(void);
uint32_t menu_bytes(void);

/* submenus.c: the HDR screen and Backlight. */
uint32_t sub_rows(void);
void sub_text(uint32_t row, char *out);
uint32_t sub_greyed(uint32_t row);
void sub_select(uint32_t row);
void sub_tick(void); /* the open screen follows what changes by itself */

/* options.c: the fixes and the two options. */
#ifdef BACKLIGHT_RECIPES
#define OPTION_ROWS 9u
#else
#define OPTION_ROWS 7u
#endif
void option_text(uint32_t row, char *out);
uint32_t option_greyed(uint32_t row);
void option_select(uint32_t row);

/* screens.c: append and end; each returns the new end. */
char *put(char *out, const char *text);
char *put_number(char *out, uint32_t value);

/* signal.c */
void signal_read(void);
uint32_t signal_rows(void);
void signal_text(uint32_t row, char *out);
void signal_tick(void);
void source_size(uint32_t record, uint32_t *width, uint32_t *height, uint32_t *interlaced);

#endif
