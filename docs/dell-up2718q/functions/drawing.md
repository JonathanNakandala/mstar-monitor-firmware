# Functions: menu drawing and fonts

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Menu drawing

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x25b8c9` | `stock_osd_pool_string_find` | 111 | name-low | looks like it |   |
| `0x25b938` | `stock_osd_pool_string_concat` | 214 | name-low | looks like it |   |
| `0x25ce11` | `stock_osd_cjk_pool_string_find` | 156 | name-medium | behaviour |   |
| `0x25cead` | `stock_osd_cjk_pool_string_concat` | 439 | name-low | looks like it |   |
| `0x2600fc` | `stock_osd_render_ascii` | 240 | name-medium | behaviour |   |
| `0x26bb2f` | `stock_osd_contrast_step` | 524 | name-medium | behaviour |   |
| `0x26d2ed` | `stock_osd_brightness_cal_apply_a` | 680 | name-none | not recorded |   |
| `0x26d93e` | `stock_osd_brightness_step_apply` | 654 | name-medium | behaviour |   |
| `0x28442d` | `stock_osd_boot_logo_reload` | 59 | name-medium | behaviour |   |
| `0x284b2c` | `stock_zui_event_loop_step` | 182 | name-medium | behaviour |   |
| `0x284c33` | `stock_zui_class_accepts_message` | 236 | name-medium | behaviour |   |
| `0x286197` | `stock_osd_language_fonts_apply` | 70 | name-low | looks like it |   |
| `0x293aa5` | `stock_zui_transition_effect_step` | 7,525 | name-medium | its texts |   |
| `0x29580a` | `stock_osd_effect_start` | 690 | name-medium | behaviour |   |
| `0x296dfc` | `stock_osd_clear_surface` | 112 | name-low | looks like it |   |
| `0x296e6c` | `stock_osd_create_surface` | 181 | name-medium | behaviour |   |
| `0x296f21` | `stock_osd_flip_full` | 343 | name-medium | behaviour |   |
| `0x297078` | `stock_osd_show_and_sync_buffers` | 141 | name-low | looks like it |   |
| `0x297105` | `stock_osd_blit_dirty_rect` | 495 | name-low | looks like it |   |
| `0x29786e` | `stock_osd_surface_state_clear` | 32 | name-medium | behaviour |   |
| `0x299307` | `stock_zui_ball_progress_win_proc` | 467 | name-low | library match |   |
| `0x29a691` | `stock_zui_debug_print_draw_text_width` | 257 | name-medium | its texts |   |
| `0x29a93e` | `stock_osd_bitmap_blit_scaled_b` | 718 | name-low | callers |   |
| `0x2a0820` | `stock_osd_string_length` | 94 | name-low | looks like it |   |
| `0x2a0da3` | `stock_osd_text_draw_with_glyph_info` | 770 | name-low | callers |   |
| `0x2a24d0` | `stock_osd_gfx_blit_gwin_to_gwin` | 293 | name-low | looks like it |   |
| `0x2a26fb` | `stock_gfx_image_slot_register` | 163 | name-medium | behaviour |   |
| `0x2a279e` | `stock_gfx_image_slot_free` | 34 | tested | see the header | `uint32_t (uint32_t n)` |
| `0x2a2abb` | `stock_ge_font_register` | 316 | name-medium | behaviour |   |
| `0x2a4ae4` | `stock_ge_set_rotate` | 27 | tested | see the header | `uint32_t (uint32_t v)` |
| `0x2a4aff` | `stock_ge_set_option_0x11` | 27 | tested | see the header | `uint32_t (uint32_t v)` |
| `0x2a4b1a` | `stock_ge_set_option_0x12` | 27 | tested | see the header | `uint32_t (uint32_t v)` |
| `0x2a4cee` | `stock_ge_call_2caa` | 39 | name-medium | behaviour |   |
| `0x2a4d15` | `stock_ge_call_if_initialised_4510_family` | 29 | name-medium | behaviour |   |
| `0x2a4eb8` | `stock_ge_draw_bitmap` | 233 | name-medium | behaviour |   |
| `0x2a50bb` | `stock_ge_call_with_two_addresses` | 78 | name-medium | behaviour |   |
| `0x2a5195` | `stock_ge_set_clip_window_corners` | 75 | tested | see the header | `uint32_t (const uint16_t *a, const uint16_t *b)` |
| `0x2a51e0` | `stock_ge_draw_rect` | 426 | name-medium | behaviour |   |
| `0x2a54dd` | `stock_ge_draw_line` | 421 | name-low | looks like it |   |
| `0x2a5728` | `stock_ge_set_const_color` | 87 | name-medium | behaviour |   |
| `0x2a5853` | `stock_osd_ge_init` | 111 | name-medium | behaviour |   |
| `0x2a7a50` | `stock_ge_set_reg0_bit15_checked` | 12 | name-medium | behaviour |   |
| `0x2a7dad` | `stock_ge_set_chip_table` | 13 | name-medium | behaviour |   |
| `0x2a81a9` | `stock_ge_wait_queue_space` | 228 | name-medium | behaviour |   |
| `0x2a82e8` | `stock_ge_wait_idle` | 111 | name-low | looks like it |   |
| `0x2a83a7` | `stock_ge_read_record_u16` | 192 | name-high | library match |   |
| `0x2a859b` | `stock_ge_reg2b_low_byte_set` | 158 | name-low | looks like it |   |
| `0x2a8639` | `stock_ge_set_reg0_bit10` | 64 | name-low | looks like it |   |
| `0x2a8679` | `stock_ge_set_reg12_coefficient` | 73 | name-low | looks like it |   |
| `0x2a877f` | `stock_ge_init_hardware` | 301 | name-medium | behaviour |   |
| `0x2a8a7b` | `stock_gop_fb_record_address` | 54 | tested | see the header | `uint32_t (uint32_t id)` |
| `0x2a8ab1` | `stock_gop_translate_color_format` | 192 | name-low | looks like it |   |
| `0x2a8bef` | `stock_gop_fb_list_unlink` | 199 | name-medium | behaviour |   |
| `0x2a8cb6` | `stock_gop_fb_format_to_hw_code` | 177 | name-low | looks like it |   |
| `0x2a8d77` | `stock_gop_gwin_id_valid` | 38 | tested | see the header | `uint32_t (uint32_t id)` |
| `0x2a8d9d` | `stock_gop_gwin_has_valid_fb` | 157 | name-low | looks like it |   |
| `0x2a8e93` | `stock_gop_adjust_gwin_geometry` | 181 | name-medium | behaviour |   |
| `0x2a91a8` | `stock_gop_get_fbid_of_gwin` | 139 | name-low | looks like it |   |
| `0x2a9233` | `stock_gop_destroy_fb` | 207 | name-low | looks like it |   |
| `0x2a9302` | `stock_gop_destroy_fb_api` | 55 | name-medium | behaviour |   |
| `0x2a934d` | `stock_gop_fb_slot_taken` | 73 | name-low | looks like it |   |
| `0x2a9396` | `stock_gop_find_free_fbid` | 67 | name-medium | behaviour |   |
| `0x2a93d9` | `stock_gop_gwin_has_valid_fb_api` | 63 | name-low | looks like it |   |
| `0x2a9512` | `stock_gop_get_pair_10_11` | 129 | name-medium | behaviour |   |
| `0x2a9593` | `stock_gop_context_create` | 320 | name-medium | behaviour |   |
| `0x2a96d3` | `stock_gop_plane_set_1f38_bit15` | 79 | name-medium | behaviour |   |
| `0x2a9722` | `stock_gop_get_current_plane` | 24 | name-medium | behaviour |   |
| `0x2a978a` | `stock_gop_palette_init` | 88 | name-medium | behaviour |   |
| `0x2a97e2` | `stock_gop_gwin_is_enabled_api` | 78 | name-low | looks like it |   |
| `0x2a9830` | `stock_gop_enabled_gwin_mask` | 91 | name-low | looks like it |   |
| `0x2a9c03` | `stock_gop_index_of_gwin` | 384 | name-medium | behaviour |   |
| `0x2a9f6a` | `stock_gop_switch_plane` | 69 | name-medium | behaviour |   |
| `0x2ab5bd` | `stock_gop_set_plane_hstart` | 388 | name-medium | behaviour |   |
| `0x2ab741` | `stock_gop_set_stretch_window` | 279 | name-medium | behaviour |   |
| `0x2ab858` | `stock_gop_plane_init` | 114 | name-medium | behaviour |   |
| `0x2abe06` | `stock_gop_drv_plane_of_gwin` | 85 | name-low | looks like it |   |
| `0x2abf2d` | `stock_gop_ctx_flag_1cf0_set` | 6 | name-low | looks like it |   |
| `0x2abf33` | `stock_gop_ctx_byte_1868_1` | 9 | name-medium | behaviour |   |
| `0x2abf3c` | `stock_gop_get_address_unit` | 24 | name-medium | behaviour |   |
| `0x2abfb0` | `stock_gop_set_bit_1f38` | 92 | name-medium | behaviour |   |
| `0x2ac00c` | `stock_gop_set_reg_1f1c` | 66 | name-medium | behaviour |   |
| `0x2ac0e1` | `stock_gop_gwin_is_enabled` | 289 | name-low | looks like it |   |
| `0x2ac3f3` | `stock_gop_status_bit` | 126 | name-medium | behaviour |   |
| `0x2ac5da` | `stock_gop_set_gwin_address` | 74 | name-medium | behaviour |   |
| `0x2ac638` | `stock_gop_write_window_geometry` | 1,109 | name-medium | its texts |   |
| `0x2ad13c` | `stock_gop_read_window_geometry` | 945 | name-medium | its texts |   |
| `0x2ad4ed` | `stock_gop_checked_tail_call` | 71 | name-medium | behaviour |   |
| `0x2ad534` | `stock_gop_set_stretch_x` | 147 | name-medium | behaviour |   |
| `0x2ad5c7` | `stock_gop_select_plane_bank` | 12 | name-medium | behaviour |   |
| `0x2ad5d3` | `stock_gop_set_plane_bit13` | 144 | name-medium | behaviour |   |
| `0x2ad663` | `stock_gop_set_plane_bit12` | 144 | name-medium | behaviour |   |
| `0x2adf6f` | `stock_gop_set_reg_1f48` | 110 | name-medium | behaviour |   |
| `0x2ae77f` | `stock_gop_gwin_write_field12` | 115 | name-medium | behaviour |   |
| `0x2ae7f2` | `stock_gop_drv_gwin_set_blending` | 99 | name-medium | behaviour |   |
| `0x2ae855` | `stock_gop1_palette_write_range` | 414 | name-medium | behaviour |   |
| `0x2aedc7` | `stock_gop_palette_set_queue_buffer` | 214 | name-medium | behaviour |   |
| `0x2aeec7` | `stock_gop_init_plane` | 675 | name-medium | behaviour |   |
| `0x2af16a` | `stock_gop_context_init_static` | 281 | name-medium | behaviour |   |
| `0x2af283` | `stock_gop_map_register_bases` | 113 | name-medium | behaviour |   |
| `0x2af375` | `stock_gop_chip_config_init` | 126 | name-medium | behaviour |   |
| `0x2af3f3` | `stock_gop_drv_plane_gwin_count` | 55 | name-low | looks like it |   |
| `0x2af42a` | `stock_gop_drv_gwin_id_of_plane_index` | 106 | name-low | looks like it |   |
| `0x2af787` | `stock_gop_clear_reg0_bit9` | 52 | name-medium | behaviour |   |
| `0x2af7bb` | `stock_gop_gwin_set_format_field` | 160 | name-medium | behaviour |   |
| `0x2af935` | `stock_gop_gwin_set_alpha_blending` | 343 | name-medium | behaviour |   |
| `0x2afa93` | `stock_gop_set_destination` | 156 | name-low | looks like it |   |
| `0x2afb2f` | `stock_gop_set_mux_default` | 30 | name-medium | behaviour |   |
| `0x2afcf1` | `stock_gop_mux_move_to_position2` | 143 | name-medium | behaviour |   |
| `0x2affee` | `stock_gop_get_destination` | 182 | name-low | looks like it |   |
| `0x2b00a4` | `stock_gop_mux_update_2f0a` | 230 | name-medium | behaviour |   |
| `0x2b0298` | `stock_gop_read_1476_bit` | 94 | name-medium | behaviour |   |
| `0x2b02f6` | `stock_gop_private_init` | 48 | name-medium | behaviour |   |
| `0x2b0326` | `stock_gop_append_record` | 105 | name-medium | behaviour |   |

## Fonts

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2561e5` | `stock_font_row12_unpack` | 59 | name-low | looks like it |   |
| `0x256220` | `stock_font_row12_unpack_pair` | 53 | name-low | looks like it |   |
| `0x256255` | `stock_glyph_2bpp_set_pixel_mask` | 60 | name-low | looks like it |   |
| `0x256af7` | `stock_osd_font_2bpp_page_upload_a` | 472 | name-none | not recorded |   |
| `0x256ccf` | `stock_osd_font_2bpp_page_upload_b` | 456 | name-none | not recorded |   |
| `0x257163` | `stock_osd_font_load_shadow` | 932 | name-low | looks like it |   |
| `0x257507` | `stock_font_upload_glyph_hshift` | 540 | name-low | looks like it |   |
| `0x257723` | `stock_osd_font_upload_six_cells_0xa2` | 438 | name-low | looks like it |   |
| `0x257c9a` | `stock_osd_font_load_offset` | 862 | name-low | looks like it |   |
| `0x257ff8` | `stock_font_upload_glyph_vshift` | 567 | name-low | looks like it |   |
| `0x2582f2` | `stock_osd_font_page_load` | 476 | name-none | not recorded |   |
| `0x25d064` | `stock_osd_cjk_string_compose` | 630 | name-none | not recorded |   |
| `0x25fddc` | `stock_osd_glyph_blank_columns` | 103 | name-medium | behaviour |   |
| `0x2604e1` | `stock_font_ram_set_write_address` | 234 | name-medium | behaviour |   |
| `0x260780` | `stock_osd_font_cell_loop_27x` | 602 | name-none | not recorded |   |
| `0x285468` | `stock_font_load_list` | 107 | name-medium | behaviour |   |
| `0x2854d3` | `stock_font_set_load` | 44 | name-medium | behaviour |   |
| `0x29ec0b` | `stock_font_buffers_reset` | 34 | name-medium | behaviour |   |
| `0x2a087e` | `stock_osd_text_line_draw` | 1,317 | name-medium | behaviour |   |
| `0x2a27ef` | `stock_font_glyph_index` | 353 | name-medium | behaviour |   |
| `0x2b1843` | `stock_osd_font_upload_2bpp` | 510 | name-medium | behaviour |   |
| `0x2b1a41` | `stock_osd_font_upload_1bpp_rle` | 445 | name-medium | behaviour |   |
| `0x2b1bfe` | `stock_glyph_shift_columns` | 166 | name-low | looks like it |   |
| `0x2b1ca4` | `stock_glyph_clear_buffer` | 18 | tested | see the header | `uint16_t * (uint16_t *p)` |
| `0x2b1dee` | `stock_osd_font_write_glyph_1bpp` | 119 | name-low | looks like it |   |
| `0x2b24d7` | `stock_glyph_merge_shifted` | 106 | name-low | looks like it |   |
| `0x2b2541` | `stock_osd_string_pad_to_12` | 242 | name-medium | behaviour |   |
| `0x2b2633` | `stock_osd_string_render_glyph_merge` | 2,122 | name-medium | behaviour |   |
