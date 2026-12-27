# patchkit menu helper: one selectable row in a list of the UP2718Q main menu

Emulator only. `osd_row.{h,c}` append a real row (highlight, up/down ring, select, back) under the last row of a list of
ZUI page 1. Example: [menu-row](../../../examples/menu-row/README.md) (a toggle held in RAM, under "Reset Display").

## Use

The user file defines three things from `osd_row.h`:

    const struct osd_row_config osd_row = {.list = 175, .first_row = 176, .last_row = 186, .last_label = 187, .pitch = 55};
    const uint16_t *osd_row_text(void);   /* label, UTF-16 */
    void osd_row_select(void);            /* select key; the label is repainted afterwards */

The window ids and the pitch of a list are read from the firmware's own window tables. The description lists
`sources = ["row.c", "../../compiler/patchkit/menu/osd_row.c"]` and the five hooks, as in the example's `patch.toml`:

| hook | function | why |
|---|---|---|
| before | `0x290f46`, page 1 opener | rebuild the relocated window, position and style tables and point the page at them |
| after | `0x298a93`, ShowWindow | the new ids are outside every id range: show and hide them with the last row; repaint them on any other call (submenus) |
| after | `0x298612`, MoveWindow | follow the last row when the layout code moves a parent of the list |
| after | `zui_state_text_win_proc` | draw the label's text (no spare text record or string id exists) |
| around | `osd_main_menu_action_dispatcher` | select and back while the new row has the focus |

## Limits

* One row per patch. `osd_row.c` uses fixed ids (1221, 1222) and fixed RAM.
* Page 1 only. Tried only with the Display list (175). Other lists need their own ids and a key walk; a list whose rows are
  greyed or omitted by state, or whose last row moves at run time, was not considered.
* Select is for rows whose key map may be replaced by the "select = 0x2b2" map. There is no value column, mark or submenu.
* Back is "what stock does for the last row": the focus word is set to that row for one call.
* The tables and the user's word (53,828 bytes) are one block from the application's own allocator (`stock_heap_alloc`), taken at
  the first open and never freed; if it fails the menu stays stock. The page's window list pointer says where it is.
* The word is zeroed when the menu first opens and lasts until power off. Nothing is written to EEPROM.
* One English text for every language. Font is that of the "Reset Display" label; colour is what stock would give the
  last row's label in the same state.
* The new row has the highest id, so it is painted after everything else: a dialog that overlaps it without hiding the
  list or the last row would be painted under it. None was seen in the walks.
