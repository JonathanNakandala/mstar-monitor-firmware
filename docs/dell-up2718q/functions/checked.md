# Functions with a checked description

The functions and variables of the Dell UP2718Q's program that have a typed prototype and were looked at closely, for calling from a patch. Read [how to use them](../functions.md) first. Addresses are for the program M2T102 only.

**Call from** says where a call can be made: the [main loop](../../chip/running.md#the-main-loop) or an interrupt handler. "Inferred" means worked out from the code and not tried; "not known" means just that.

## Menu windows

A *window* is one item of an on-screen menu page, known by its number (`id`). These work on the page that is open: the program sets up the page's variables only when it opens a page, so with no menu open there is nothing valid to read.

### stock_main_menu_open

```c
void stock_main_menu_open(void);
```

`0x290f46`, 280 bytes, **read-medium**. Opens the main menu: sets the page's variables, builds the window states and draws the page.

* **Arguments:** None.
* **Changes:** The open page and everything that goes with it.
* **Call from:** Main loop (the menu code runs there). Not from an interrupt (inferred). Too long to run as one call in the emulator.
* **Used in:** `examples/menu-row/patch.toml`

### stock_window_show

```c
uint32_t stock_window_show(uint16_t id, uint8_t on);
```

`0x298a93`, 335 bytes, **exercised**. Shows or hides a window and the windows under it in the menu's tree.

* **Arguments:** `id`: the window. `on`: 1 show, 0 hide. Returns 1, or 0 for `id` 0xffff.
* **Changes:** The shown bit of the window and its subtree, sends them messages, marks areas for repainting, and may move the focus.
* **Call from:** Main loop, with a page open. Interrupt: not known; do not.
* **Used in:** `examples/menu-row/patch.toml`, `compiler/patchkit/examples/stock_api/calls.c`, `compiler/patchkit/menu/osd_row.c`

### stock_window_move

```c
uint32_t stock_window_move(uint16_t id, int16_t x, int16_t y);
```

`0x298612`, 376 bytes, **exercised**. Puts a window at a new position. The windows under it move by the same distance.

* **Arguments:** `id`: the window (up to 0x7cf). `x`, `y`: the new position. Returns 0 for a larger `id`.
* **Changes:** The run-time rectangles, and marks areas for repainting.
* **Call from:** Main loop, with a page open. Interrupt: not known; do not.
* **Used in:** `examples/menu-row/patch.toml`, `compiler/patchkit/examples/stock_api/calls.c`, `compiler/patchkit/menu/osd_row.c`

### stock_window_focus_set

```c
uint32_t stock_window_focus_set(uint16_t id);
```

`0x29878a`, 388 bytes, **exercised**. Gives a window the focus, the highlight that the buttons move.

* **Arguments:** `id`: the window, or 0xffff for none. Returns 1 when set, 0 when refused (the window cannot take the focus, is hidden or disabled, or has it already).
* **Changes:** The focus variable; sends messages and marks both windows for repainting.
* **Call from:** Main loop, with a page open. Interrupt: not known; do not.
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`

### stock_window_focus_get

```c
uint16_t stock_window_focus_get(void);
```

`0x297e9c`, 10 bytes, **exercised**. Gives the number of the window that has the focus.

* **Arguments:** None. Returns the number, 0xffff for none.
* **Changes:** Nothing.
* **Call from:** Main loop. It reads one word, so an interrupt can call it too (inferred).
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`

### stock_window_rect_get

```c
void stock_window_rect_get(uint16_t id, struct stock_osd_rect *out);
```

`0x2981fb`, 104 bytes, **exercised**. Copies a window's rectangle as it is on screen now.

* **Arguments:** `id`: the window. `out`: where to put it; left as it was for `id` 0xffff or above 0x7cf.
* **Changes:** Only `*out`.
* **Call from:** Main loop, with a page open. Interrupt: not known.
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`

### stock_page_state_build

```c
uint32_t stock_page_state_build(void);
```

`0x297ec2`, 297 bytes, **exercised**. Builds the shown and disabled marks and the rectangles of all windows of the open page.

* **Arguments:** None. Returns 1, or 0 for a page of more than 1983 windows.
* **Changes:** The page's marks and rectangles, so earlier moves and hides are lost.
* **Call from:** Main loop, with a page open. Interrupt: not known; do not.
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`

## Drawing

How these fit together: [Drawing on the screen](../../osd/drawing.md).

### stock_text_record_load

```c
void stock_text_record_load(uint16_t index, struct stock_osd_text_record *out);
```

`0x295c80`, 52 bytes, **exercised**. Reads the text settings (font and look) of entry `index` from a table.

* **Arguments:** `index`: entry number; no range check was seen. `out`: the record to fill. The caller sets `text`.
* **Changes:** Only `*out`.
* **Call from:** Main loop. It reads a fixed table and writes `*out`, so an interrupt can call it too (inferred).
* **Used in:** `examples/drawing/glue.c`, `compiler/patchkit/examples/stock_api/calls.c`, `compiler/patchkit/menu/osd_row.c`

### stock_text_colour_for_state

```c
uint32_t stock_text_colour_for_state(uint16_t id, uint32_t state, uint32_t argb);
```

`0x284d26`, 26 bytes, **exercised**. Gives the text colour for a window in a given state.

* **Arguments:** `id`: the window. `state`: 0 normal, 1 focused, 2 disabled. `argb`: the colour to use when the page has no rule of its own. Returns a colour.
* **Changes:** Nothing seen for page 0; pages 1 and 2 hand over to their own routines, which were not checked.
* **Call from:** Main loop. Interrupt: not known.
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`, `compiler/patchkit/menu/osd_row.c`

### stock_osd_draw_primitive

```c
void stock_osd_draw_primitive(uint32_t kind, const void *record, struct stock_osd_draw_context *context, const struct stock_osd_rect *rect);
```

`0x295da8`, 1,853 bytes, **read-high**. Draws one thing on the menu's surface: the kind says whether it is a rectangle, a picture, text (6, UTF-16) and so on, up to 9.

* **Arguments:** `kind`; `record`: what to draw, a layout that depends on `kind`; `context`: the buffer, clip rectangle and focused and disabled flags; `rect`: where.
* **Changes:** Pixels of the menu's surface, through the drawing hardware.
* **Call from:** Main loop, from a window procedure or menu code. Not from an interrupt (inferred: it programs the drawing hardware).
* **Used in:** `examples/drawing/glue.c`, `compiler/patchkit/examples/stock_api/calls.c`, `compiler/patchkit/menu/osd_row.c`

### stock_osd_fill_surface_rect

```c
void stock_osd_fill_surface_rect(const uint8_t *buffer, uint32_t argb, const struct stock_osd_rect *rect);
```

`0x296d7e`, 126 bytes, **exercised**. Fills a rectangle of a menu buffer with one colour.

* **Arguments:** `buffer`: the address of the buffer's number (one byte). `argb`: the colour. `rect`: where.
* **Changes:** Pixels of that buffer, through the drawing hardware.
* **Call from:** Main loop. Not from an interrupt (inferred: it programs the drawing hardware).
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`

### stock_zui_state_text_win_proc

```c
uint32_t stock_zui_state_text_win_proc(uint16_t id, const struct stock_zui_message *message);
```

`0x299875`, 196 bytes, **read-high**. The window procedure of a text that looks different when focused or disabled. The menu code calls it; a patch wraps it to change what it paints.

* **Arguments:** `id`: the window. `message`: message code and data (0x1e: paint). Returns 0 after painting, else what the default procedure gives.
* **Changes:** Pixels, when painting.
* **Call from:** Main loop, when the menu code sends the window a message. Calling it by hand was not tried.
* **Used in:** `examples/menu-row/patch.toml`

### stock_osd_main_menu_action_dispatcher

```c
uint32_t stock_osd_main_menu_action_dispatcher(uint32_t action);
```

`0x28df9b`, 11,039 bytes, **read-high**. Does what a main menu row does when chosen: a long list of "if the action is this number, do that".

* **Arguments:** `action`: the action number. Returns 0 or 1.
* **Changes:** Depends on the action: settings, the screen, and in places more. Some actions reset settings.
* **Call from:** Main loop. Do not call it with a number whose effect you have not read. Interrupt: no.
* **Used in:** `examples/drawing/glue.c`, `examples/menu-row/patch.toml`, `compiler/patchkit/menu/osd_row.c`

## Memory and time

For comparing times, use the millisecond counter as the [patch tool's description](https://github.com/JonathanNakandala/mstar-monitor-firmware/blob/main/compiler/patchkit/README.md) says: subtract, never compare with a deadline.

### stock_heap_alloc

```c
void * stock_heap_alloc(uint32_t bytes);
```

`0x2e36a0`, 3,915 bytes, **exercised**. Takes a block of memory from the program's heap. No routine to give it back is described here.

* **Arguments:** `bytes`: the size. Returns the address, or 0 when there is none left. The contents are not cleared (inferred).
* **Changes:** The heap.
* **Call from:** Main loop. Interrupt: not known; do not.
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`, `compiler/patchkit/menu/osd_row.c`

### stock_task_delay_ms

```c
void stock_task_delay_ms(uint32_t milliseconds);
```

`0x2b056b`, 50 bytes, **read-high**. Waits, doing nothing else, until the millisecond counter has moved on.

* **Arguments:** `milliseconds`; below 10 it waits one more.
* **Changes:** Nothing, but buttons, menu and control messages all wait with it.
* **Call from:** Main loop, for short waits. Not from an interrupt (inferred: the counter it waits for is advanced by the timer interrupt).
* **Used in:** `compiler/patchkit/examples/stock_api/calls.c`

## HDR curve arithmetic

Both only work out a number. They change nothing.

### stock_pq_eotf_code16

```c
uint32_t stock_pq_eotf_code16(uint32_t code);
```

`0x2b66f5`, 163 bytes, **read-high**. Turns a PQ (ST 2084) signal value into light, by a table with interpolation.

* **Arguments:** `code`: 0 to 0xffff; larger is taken as 0xffff. Returns the light value.
* **Changes:** Nothing.
* **Call from:** Main loop or interrupt (inferred: it only reads a table and returns).
* **Used in:** None

### stock_pq_code10_from_nits

```c
uint32_t stock_pq_code10_from_nits(uint32_t nits, uint32_t unit);
```

`0x2b6c1b`, 218 bytes, **read-high**. Turns a brightness into the 10-bit PQ signal value.

* **Arguments:** `nits`: the brightness. `unit`: 0 for 1 cd/m2, 1 for 0.0001 cd/m2. Returns 0 to 1023.
* **Changes:** Nothing.
* **Call from:** Main loop or interrupt (inferred: it only reads a table and returns).
* **Used in:** None

## Variables and tables

Not functions, but declared in the same header. A variable of the open page means nothing while no menu is open.

| Address | Name | Type | How sure | What it holds |
| --- | --- | --- | --- | --- |
| `0x3e7c14` | `stock_osd_window_records` | `const struct stock_zui_window[1221]` | read-high | Page 1's window records as they are in the program file. |
| `0x3effbc` | `stock_osd_tables` | `struct stock_zui_page[7]` | read-high | One description per menu page (1 to 6; entry 0 is unused). |
| `0x3f18d8` | `stock_main_page_positions` | `const struct stock_zui_position[1221]` | read-high | Page 1's positions as they are in the program file. |
| `0x3f67a4` | `stock_page_position_tables` | `const struct stock_zui_position *[7]` | read-high | The position table of each page, read at every open. |
| `0x3f67c0` | `stock_main_page_styles` | `const struct stock_zui_style[1221]` | read-high | Page 1's styles as they are in the program file. |
| `0x3fb68c` | `stock_page_style_tables` | `const struct stock_zui_style *[7]` | read-high | The style table of each page, read at every open. |
| `0x3fdf3c` | `stock_select_row_button_map` | `const uint8_t[]` | read-high | Button map of a row whose select button resets the display. |
| `0x3fe22c` | `stock_focus_window` | `volatile uint16_t` | exercised | Window with the focus, 0xffff none. |
| `0x46a470` | `stock_ddc_last_code` | `volatile uint8_t` | read-high | Code of the last DDC/CI write from the computer. |
| `0x46a484` | `stock_ddc_last_value` | `volatile uint8_t[2]` | read-high | Value of the last DDC/CI write, low byte first. |
| `0x46a4cc` | `stock_page_window_list` | `const struct stock_zui_window *volatile` | exercised | The open page's window records; 0 when no page is open. |
| `0x46a4d4` | `stock_page_alpha_list` | `const void *volatile` | exercised | The open page's list of per-window transparency. |
| `0x46a4dc` | `stock_page_positions` | `const struct stock_zui_position *volatile` | exercised | The open page's position table. |
| `0x46a4e0` | `stock_page_window_count` | `volatile uint16_t` | exercised | Number of windows of the open page. |
| `0x46a4ec` | `stock_page_styles` | `const struct stock_zui_style *volatile` | exercised | The open page's style table. |
| `0x46e088` | `stock_ui_state` | `volatile uint8_t` | read-high | What the menu is doing: 0x10 nothing open over a picture, 0x18 main menu. |
| `0x46e134` | `stock_ui_page` | `volatile uint32_t` | exercised | Number of the open menu page. |
| `0x46e1c0` | `stock_shown_window_bits` | `uint32_t *volatile` | exercised | One bit per window of the open page: set while shown. |
| `0x46e644` | `stock_window_rects` | `struct stock_osd_rect[2000]` | exercised | Where each window of the open page is now. |
| `0x4878a3` | `stock_ddc_reply_9b` | `uint8_t[6]` | read-high | The six bytes that the reply to the F1 9B message sends. |
