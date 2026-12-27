# Functions: part not known

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Part not known

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2351a9` | `stock_reg102f_index_clear` | 66 | name-medium | behaviour |   |
| `0x23d444` | `stock_get_g46b9fe_b` | 10 | name-low | neighbours |   |
| `0x23d462` | `stock_get_g3bea7e_h` ‡ | 10 | name-low | neighbours |   |
| `0x23d476` | `stock_get_g3bea7c_h` ‡ | 10 | name-low | neighbours |   |
| `0x23d494` | `stock_get_g3bea78_w` ‡ | 10 | name-low | neighbours |   |
| `0x23d4a8` | `stock_get_g3bea76_h` ‡ | 10 | name-low | neighbours |   |
| `0x23d4bc` | `stock_get_g46b9fd_b` ‡ | 10 | name-low | neighbours |   |
| `0x245a61` | `stock_delay_nop` | 4 | name-low | looks like it |   |
| `0x25da2e` | `stock_get_g52de11_b` | 10 | name-low | neighbours |   |
| `0x2674d4` | `stock_get_g3bfd70_field_c7b` | 14 | name-low | neighbours |   |
| `0x27ef6e` | `stock_id_triple_fill_by_kind` | 75 | name-low | looks like it |   |
| `0x2831ca` | `stock_get_g3bfd70_field_c1a` | 14 | name-low | neighbours |   |
| `0x2831d8` | `stock_get_g3bfd70_field_c1b` | 14 | name-low | neighbours |   |
| `0x2831e6` | `stock_get_g3bfd70_field_c1c` | 14 | name-low | neighbours |   |
| `0x2831f4` | `stock_get_g3bfd70_field_c20` | 14 | name-low | neighbours |   |
| `0x283202` | `stock_get_g3bfd70_field_c21` | 14 | name-low | neighbours |   |
| `0x283210` | `stock_get_g3bfd70_field_c22` | 14 | name-low | neighbours |   |
| `0x28321e` | `stock_get_g3bfd70_field_c17` | 14 | name-low | neighbours |   |
| `0x28322c` | `stock_get_g3bfd70_field_c18` | 14 | name-low | neighbours |   |
| `0x28323a` | `stock_get_g3bfd70_field_c19` | 14 | name-low | neighbours |   |
| `0x283248` | `stock_get_g3bfd70_field_c23` | 14 | name-low | neighbours |   |
| `0x283256` | `stock_get_g3bfd70_field_c24` | 14 | name-low | neighbours |   |
| `0x283264` | `stock_get_g3bfd70_field_c25` | 14 | name-low | neighbours |   |
| `0x283272` | `stock_get_g3bfd70_field_c1d` | 14 | name-low | neighbours |   |
| `0x283280` | `stock_get_g3bfd70_field_c1e` | 14 | name-low | neighbours |   |
| `0x28328e` | `stock_get_g3bfd70_field_c1f` | 14 | name-low | neighbours |   |
| `0x28329c` | `stock_get_g3bfd70_field_c14` | 14 | name-low | neighbours |   |
| `0x2832aa` | `stock_get_g3bfd70_field_c15` | 14 | name-low | neighbours |   |
| `0x2832b8` | `stock_get_g3bfd70_field_c16` | 14 | name-low | neighbours |   |
| `0x2832c6` | `stock_get_g3bfd70_field_c26` | 14 | name-low | neighbours |   |
| `0x2832d4` | `stock_get_g3bfd70_field_c27` | 14 | name-low | neighbours |   |
| `0x2832e2` | `stock_get_g3bfd70_field_c28` | 14 | name-low | neighbours |   |
| `0x2832f0` | `stock_get_g3bfd70_field_c29` | 14 | name-low | neighbours |   |
| `0x2832fe` | `stock_get_g3bfd70_field_c31` | 14 | name-low | neighbours |   |
| `0x28330c` | `stock_get_g3bfd70_field_c2e` | 14 | name-low | neighbours |   |
| `0x28331a` | `stock_get_g3bfd70_field_c2f` | 14 | name-low | neighbours |   |
| `0x283328` | `stock_get_g3bfd70_field_c30` | 14 | name-low | neighbours |   |
| `0x283336` | `stock_get_g3bfd70_field_c3a` | 14 | name-low | neighbours |   |
| `0x29950e` | `stock_zui_button_click_flash_win_proc` | 138 | name-low | library match |   |
| `0x29a5c2` | `stock_zui_punctuated_text_win_proc` | 207 | name-low | library match |   |
| `0x29d0ab` | `stock_zui_scrolling_text_win_proc` | 411 | name-low | callers |   |
| `0x29d30f` | `stock_zui_percent_bar_win_proc` | 434 | name-low | callers |   |
| `0x29d9d8` | `stock_zui_rotated_window_win_proc` | 376 | name-low | callers |   |
| `0x2a27c0` | `stock_set_g472530_b` | 10 | name-low | looks like it |   |
| `0x2a37f3` | `stock_stub_bdma_set_param` | 4 | name-low | looks like it |   |
| `0x2b03a3` | `stock_delay_busy_us` | 38 | read-medium | see the header | `void (uint32_t microseconds)` |
| `0x2b054c` | `stock_time_ms` | 4 | read-high | see the header | `uint32_t (void)` |
| `0x2d72a4` | `stock_struct_field_copy_blob` | 1,443 | name-none | not recorded |   |
| `0x2da4b0` | `stock_clear_flags_4752ea` | 20 | name-medium | behaviour |   |
| `0x2dbbdc` | `stock_set_g4791f6_b` | 10 | name-low | looks like it |   |
| `0x2df815` | `stock_sprintf` | 43 | name-low | callers |   |
