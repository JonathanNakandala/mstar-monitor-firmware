# Functions: video path and timing

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Video path

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x208000` | `stock_pipe_output_window_regs_reapply` | 73 | name-medium | behaviour |   |
| `0x20821b` | `stock_backlight_curve_save_to_eeprom` | 100 | name-low | looks like it |   |
| `0x2090ae` | `stock_test_pattern_set_colour` | 290 | name-low | looks like it |   |
| `0x209565` | `stock_window_tone_lut_enable_hw` | 164 | name-low | looks like it |   |
| `0x209609` | `stock_window_pipes_flag_1a10_set` | 160 | name-low | looks like it |   |
| `0x2099b7` | `stock_window_peaking_write` | 254 | name-low | looks like it |   |
| `0x209bc3` | `stock_histogram_window_size_set` | 271 | name-low | looks like it |   |
| `0x209e01` | `stock_window_size_to_bk1b_set` | 231 | name-low | looks like it |   |
| `0x20b471` | `stock_test_pattern_full_screen` | 258 | name-medium | behaviour |   |
| `0x20b573` | `stock_test_pattern_window` | 402 | name-low | looks like it |   |
| `0x21b1cd` | `stock_hdmi_rx_port_init` † | 1,915 | name-low | looks like it |   |
| `0x21e839` | `stock_overdrive_table_reg_setup` ‡ | 102 | name-medium | behaviour |   |
| `0x21e89f` | `stock_overdrive_enable` ‡ | 81 | name-low | looks like it |   |
| `0x21eabc` | `stock_overdrive_init` | 325 | name-low | looks like it |   |
| `0x21ee05` | `stock_port_capture_event_mask_set` | 96 | name-medium | behaviour |   |
| `0x21ee65` | `stock_output_static_reg_table_apply` | 53 | tested | see the header | `void (void)` |
| `0x21ee9a` | `stock_capture_reg16_bit1_set` | 54 | name-low | looks like it |   |
| `0x21eed0` | `stock_capture_reg16_bit0_set` | 75 | name-low | looks like it |   |
| `0x21ef1b` | `stock_pipe_input_vfactor_bits_apply` | 156 | name-low | looks like it |   |
| `0x21efb7` | `stock_pipe_reg1e_mode_set` | 108 | name-low | looks like it |   |
| `0x21f023` | `stock_pipe_reg15_bits43_set` | 69 | name-low | looks like it |   |
| `0x21f068` | `stock_pipe_mask_set_reg90_bits12` | 97 | name-medium | behaviour |   |
| `0x21f0c9` | `stock_pipe_reg07_bit7_set` | 48 | tested | see the header | `void (uint32_t on, uint32_t pipe)` |
| `0x21f0f9` | `stock_pipe_source_select_set` | 90 | name-medium | behaviour |   |
| `0x21f153` | `stock_pipe_route_port_to_pipe` | 150 | name-medium | behaviour |   |
| `0x220515` | `stock_pipe_input_reg04_get` ‡ | 28 | name-medium | behaviour |   |
| `0x220531` | `stock_pipe_source_select_get` ‡ | 113 | name-low | looks like it |   |
| `0x22061e` | `stock_pipes_event_status_mask_get` ‡ | 91 | name-medium | behaviour |   |
| `0x22080c` | `stock_panel_spread_spectrum_set` ‡ | 382 | name-medium | behaviour |   |
| `0x220c5c` | `stock_pipe_mask_set_reg90_bit3` | 116 | name-low | looks like it |   |
| `0x220cd0` | `stock_pipe_mask_set_reg90_bit0` | 92 | name-low | looks like it |   |
| `0x220d89` | `stock_pipe_mask_set_reg05_bit2` | 90 | name-low | looks like it |   |
| `0x220e93` | `stock_capture_rect_reg_1c` | 50 | name-medium | behaviour |   |
| `0x220ec5` | `stock_capture_reg1e_set` | 50 | name-low | looks like it |   |
| `0x220ef7` | `stock_capture_reg18_set` | 50 | name-low | looks like it |   |
| `0x220f29` | `stock_capture_reg1a_set` | 50 | name-low | looks like it |   |
| `0x220f93` | `stock_pipe_capture_events_clear` | 84 | name-medium | behaviour |   |
| `0x221417` | `stock_output_stage_block_switch` | 130 | name-medium | behaviour |   |
| `0x221ff7` | `stock_pipe_set_output_mute` | 430 | name-medium | behaviour |   |
| `0x222284` | `stock_pipe_source_apply` | 62 | name-medium | behaviour |   |
| `0x222574` | `stock_vop_engine_window_timing_write` | 2,231 | name-low | looks like it |   |
| `0x224133` | `stock_display_pipeline_boot_chip_init` | 792 | name-low | looks like it |   |
| `0x22444b` | `stock_window_mark_split_column` | 85 | name-low | looks like it |   |
| `0x2244a0` | `stock_window_count_extra_pipes_with_width` | 73 | name-low | looks like it |   |
| `0x22451d` | `stock_framebuffer_format_bytes_per_pixel` | 162 | name-medium | behaviour |   |
| `0x224600` | `stock_pipe_attach_to_window` | 103 | name-low | looks like it |   |
| `0x224667` | `stock_pipe_partner_if_free` | 44 | name-low | looks like it |   |
| `0x224693` | `stock_pipe_find_free` | 59 | name-low | looks like it |   |
| `0x2246ce` | `stock_pipe_pick_free_2_or_3` | 36 | name-low | looks like it |   |
| `0x2246f2` | `stock_pipe1_if_free` | 16 | name-low | looks like it |   |
| `0x224702` | `stock_pipe3_if_free` | 16 | name-low | looks like it |   |
| `0x224712` | `stock_pipe_first_in_mask_unused` | 48 | name-low | looks like it |   |
| `0x224742` | `stock_pipe_find_free_extra` | 37 | name-low | looks like it |   |
| `0x22477c` | `stock_pipe_rects_reset` | 63 | name-medium | behaviour |   |
| `0x2247bb` | `stock_pipe_rects_swap` | 95 | name-low | looks like it |   |
| `0x22481a` | `stock_pipe_split_fields_reset` | 48 | name-low | looks like it |   |
| `0x22484a` | `stock_pipes_set_state` | 43 | name-low | looks like it |   |
| `0x224875` | `stock_pipe_state_from_source_mode` | 74 | name-low | looks like it |   |
| `0x2248bf` | `stock_window_x_align_not_needed` | 101 | name-low | looks like it |   |
| `0x224a58` | `stock_source_match_for_window` | 61 | name-low | looks like it |   |
| `0x224a95` | `stock_window_split_code` | 89 | name-medium | behaviour |   |
| `0x224aee` | `stock_pipes_mode_word_set` | 54 | name-low | looks like it |   |
| `0x224b24` | `stock_engine_slot_find_free` | 37 | name-medium | behaviour |   |
| `0x224b49` | `stock_source_capture_mode_code` | 58 | tested | see the header | `uint32_t (uint32_t src, uint32_t kind, uint32_t flag)` |
| `0x224bbf` | `stock_engine_slots_reset` | 90 | name-low | looks like it |   |
| `0x22520d` | `stock_pipe_framebuffer_mode_bits` | 462 | name-low | looks like it |   |
| `0x2253db` | `stock_pipe_crop_reg_0303_set` | 61 | name-medium | behaviour |   |
| `0x225511` | `stock_window_engine_slots_free` | 240 | name-medium | behaviour |   |
| `0x225601` | `stock_window_assign_split_input_slots` | 594 | name-medium | behaviour |   |
| `0x225853` | `stock_window_engine_alloc_3` | 706 | name-low | looks like it |   |
| `0x225b15` | `stock_window_assign_input_slots_two_part` | 541 | name-low | looks like it |   |
| `0x225d32` | `stock_window_assign_input_slot` | 465 | name-low | looks like it |   |
| `0x226302` | `stock_pipe_setup_window_single` | 495 | name-medium | behaviour |   |
| `0x2264f1` | `stock_window_geometry_calc` | 1,457 | name-medium | behaviour |   |
| `0x226aa2` | `stock_frame_buffer_partition` | 837 | name-low | looks like it |   |
| `0x226de7` | `stock_window_add_second_pipe` | 358 | name-low | looks like it |   |
| `0x226f4d` | `stock_window_add_second_pipe_by_column` | 429 | name-low | looks like it |   |
| `0x227150` | `stock_pipe_mask_bit_set_0x10_32` | 132 | name-low | looks like it |   |
| `0x2271d4` | `stock_pipe_soft_reset` | 293 | name-medium | behaviour |   |
| `0x2272f9` | `stock_window_memory_path_enable` | 668 | name-low | looks like it |   |
| `0x227603` | `stock_pipe_attach_to_source` | 149 | name-medium | behaviour |   |
| `0x227698` | `stock_window_alloc_extra_pipe` | 100 | name-low | looks like it |   |
| `0x2276fc` | `stock_windows_allocate_pipes` | 171 | name-low | looks like it |   |
| `0x2277a7` | `stock_sources_release_all` | 81 | name-medium | behaviour |   |
| `0x2277f8` | `stock_pipe_detach_from_source` | 266 | name-medium | behaviour |   |
| `0x227902` | `stock_window_attach_group_member_pipes` | 240 | name-low | looks like it |   |
| `0x227a6e` | `stock_window_capture_rect_set` | 1,061 | name-low | looks like it |   |
| `0x227e93` | `stock_pipe_capture_window_update` | 122 | name-medium | behaviour |   |
| `0x227f0d` | `stock_pipes_line_buffer_split_apply` | 274 | name-low | looks like it |   |
| `0x229f90` | `stock_window_engine_alloc_2` | 799 | name-medium | behaviour |   |
| `0x22af41` | `stock_window_split_setup_mode3` | 2,501 | name-low | looks like it |   |
| `0x22c459` | `stock_window_split_setup_a` | 1,954 | name-medium | behaviour |   |
| `0x22cbfb` | `stock_window_split_assign_offsets` | 363 | name-medium | behaviour |   |
| `0x22cd66` | `stock_pipe_fb_range_program` | 688 | name-low | looks like it |   |
| `0x22d016` | `stock_pipes_release` | 340 | name-medium | behaviour |   |
| `0x22d2e9` | `stock_window_split_setup_b` | 1,743 | name-low | looks like it |   |
| `0x22d9b8` | `stock_window_release_extra_pipes` | 120 | name-low | looks like it |   |
| `0x22da30` | `stock_window_split_setup_c` | 790 | name-low | looks like it |   |
| `0x22dd46` | `stock_window_drop_split_pipe` | 223 | name-low | looks like it |   |
| `0x22de25` | `stock_window_scaling_setup` | 285 | name-low | looks like it |   |
| `0x22e013` | `stock_window_scaling_update` | 1,188 | name-medium | behaviour |   |
| `0x232303` | `stock_pipe_capture_format_apply` | 668 | name-medium | behaviour |   |
| `0x23259f` | `stock_pipe_capture_scaler_apply` | 619 | name-medium | behaviour |   |
| `0x23317b` | `stock_hdmi_rx_ports_bringup` | 495 | name-low | looks like it |   |
| `0x234496` | `stock_plane16_to_rgb_triples` | 200 | name-medium | behaviour |   |
| `0x23c8bb` | `stock_ld_dma_set_trigger_mode` | 223 | name-medium | behaviour |   |
| `0x23c99a` | `stock_ld_dma_spi_command_set` | 331 | name-medium | its texts |   |
| `0x23cae5` | `stock_ld_dma_set_field_101002` | 32 | name-medium | behaviour |   |
| `0x23cb05` | `stock_ld_dma_setup_from_config` | 60 | name-low | looks like it |   |
| `0x23cb5b` | `stock_led_driver_startup_states` | 612 | name-medium | its texts |   |
| `0x23cdbf` | `stock_led_send_frame` | 1,332 | exercised | see the header | `void (const uint16_t *led_zones)` |
| `0x23d2f3` | `stock_led_table_field4_get` | 50 | name-low | looks like it |   |
| `0x23d325` | `stock_led_table_field2_get` | 50 | name-low | looks like it |   |
| `0x23d357` | `stock_led_frame_command_send` | 134 | name-low | looks like it |   |
| `0x23d3e1` | `stock_set_ld_word_46ba00` | 10 | name-medium | behaviour |   |
| `0x23d3f5` | `stock_ld_mspi_load_config` | 57 | name-medium | behaviour |   |
| `0x23d4c6` | `stock_ld_curve_write_byte` ‡ | 33 | name-medium | behaviour |   |
| `0x23d4e7` | `stock_ld_curve_read_byte` ‡ | 33 | name-low | looks like it |   |
| `0x23d5cd` | `stock_ld_set_338c_bit6` | 17 | name-medium | behaviour |   |
| `0x23d752` | `stock_ld_set_3344_high_nibble` | 22 | name-medium | behaviour |   |
| `0x23d768` | `stock_ld_set_3344_low12` | 19 | name-medium | behaviour |   |
| `0x23d77b` | `stock_ld_reset_outputs` | 62 | name-low | looks like it |   |
| `0x23d7b9` | `stock_ld_shared_block_init` | 170 | name-medium | behaviour |   |
| `0x23d863` | `stock_ld_mspi_hw_init` | 168 | name-medium | its texts |   |
| `0x23d90b` | `stock_ld_mspi_init` | 413 | name-low | looks like it |   |
| `0x23daf4` | `stock_backlight_test_pattern_select` | 34 | name-medium | behaviour |   |
| `0x23db1a` | `stock_ld_set_dimming_strength` | 73 | name-low | looks like it |   |
| `0x23db63` | `stock_ld_test_mode_set` | 70 | name-low | looks like it |   |
| `0x23dba9` | `stock_ld_select_test_mode` | 135 | name-medium | behaviour |   |
| `0x23dc30` | `stock_ld_histogram_matches_fixed_profile` ‡ | 333 | name-low | looks like it |   |
| `0x23dd7d` | `stock_ld_spi_dma_trigger` ‡ | 140 | name-low | looks like it |   |
| `0x23de6d` | `stock_ld_set_enabled` ‡ | 59 | name-medium | behaviour |   |
| `0x23def0` | `stock_ld_start` | 53 | name-medium | behaviour |   |
| `0x23df29` | `stock_ld_frame_scheduler` | 365 | name-low | looks like it |   |
| `0x23e096` | `stock_ld_tick` | 56 | exercised | see the header | `void (void)` |
| `0x23e0ce` | `stock_ld_engine_setup` | 21 | name-medium | behaviour |   |
| `0x23e7dc` | `stock_window_wait_then_set_plane_mask` | 39 | name-medium | behaviour |   |
| `0x23e9ac` | `stock_window_set_picture_controls` | 194 | name-medium | behaviour |   |
| `0x23eaf2` | `stock_brightness_apply_if_backlight_on` | 58 | name-medium | behaviour |   |
| `0x23ec84` | `stock_window_set_sharpness_peaking` | 64 | name-medium | behaviour |   |
| `0x24102f` | `stock_indirect_table_index_calc` | 252 | name-medium | behaviour |   |
| `0x24112b` | `stock_indirect_table_write_101c66` | 193 | name-medium | behaviour |   |
| `0x241451` | `stock_scaler_blank_mode_set` | 122 | name-low | looks like it |   |
| `0x24154b` | `stock_window_input_capture_rect_get` | 362 | name-low | looks like it |   |
| `0x241721` | `stock_pipes_clear_capture_events` | 215 | name-medium | behaviour |   |
| `0x2419b9` | `stock_display_pipeline_init` | 324 | name-low | looks like it |   |
| `0x242bb9` | `stock_window_callback_set` | 18 | tested | see the header | `uint32_t (uint32_t i, uint32_t fn)` |
| `0x242bcb` | `stock_window_callbacks_clear` | 35 | tested | see the header | `uint32_t (void)` |
| `0x242bee` | `stock_window_get_format_range` | 30 | tested | see the header | `uint32_t (uint32_t w, uint32_t *a, uint32_t *b)` |
| `0x242c0c` | `stock_window_format_range_set` | 24 | tested | see the header | `uint32_t (uint32_t w, uint32_t a, uint32_t b)` |
| `0x242c24` | `stock_window_get_yuv_flag` | 24 | tested | see the header | `uint32_t (uint32_t w, uint32_t *out)` |
| `0x242c3c` | `stock_window_yuv_flag_set` | 21 | tested | see the header | `uint32_t (uint32_t w, uint32_t v)` |
| `0x242c51` | `stock_window_get_byte_2f` | 24 | tested | see the header | `uint32_t (uint32_t w, uint8_t *out)` |
| `0x242cab` | `stock_window_set_byte_90` | 22 | name-low | looks like it |   |
| `0x242cc1` | `stock_window_is_yuv_path` | 35 | tested | see the header | `uint32_t (uint32_t w)` |
| `0x242ce4` | `stock_window_is_sub_kind` | 27 | tested | see the header | `uint32_t (uint32_t w)` |
| `0x242d14` | `stock_window_is_used` | 21 | name-medium | behaviour |   |
| `0x242d29` | `stock_window_source_get` | 24 | name-low | looks like it |   |
| `0x242d57` | `stock_window_record_init` | 152 | name-low | looks like it |   |
| `0x242f23` | `stock_window_source_csc_table_set` | 40 | name-low | looks like it |   |
| `0x243159` | `stock_window_plane_enable_mask_write` | 256 | name-medium | behaviour |   |
| `0x243259` | `stock_window_pipes_disable_step` | 77 | name-medium | behaviour |   |
| `0x2433f7` | `stock_window_rect_20_set` | 30 | name-low | looks like it |   |
| `0x243415` | `stock_window_get_rect_20` | 30 | name-low | looks like it |   |
| `0x243566` | `stock_window_get_range_flag` | 144 | name-medium | behaviour |   |
| `0x2435f6` | `stock_window_get_source_color_format` | 88 | name-medium | behaviour |   |
| `0x2436ac` | `stock_window_source_status_nonzero` | 76 | name-medium | behaviour |   |
| `0x2436f8` | `stock_window_set_color_format` | 48 | name-medium | behaviour |   |
| `0x243826` | `stock_window_set_mute` | 237 | name-medium | behaviour |   |
| `0x243913` | `stock_source_signal_loss_blank_windows` | 158 | name-low | looks like it |   |
| `0x2439b1` | `stock_window_signal_setup_step` | 1,221 | name-medium | behaviour |   |
| `0x243e76` | `stock_display_layout_reconfigure` | 308 | name-low | looks like it |   |
| `0x243faa` | `stock_window_pick_x_align_mask` | 61 | name-medium | behaviour |   |
| `0x243fe7` | `stock_window_rebind_source` | 253 | name-low | looks like it |   |
| `0x2440e4` | `stock_osd_dma_set_102902_bits20` | 18 | name-medium | behaviour |   |
| `0x2440f6` | `stock_osd_dma_set_102902_depth` | 29 | name-medium | behaviour |   |
| `0x244163` | `stock_dma_reg_10297e_set` | 16 | name-medium | behaviour |   |
| `0x244193` | `stock_overlay_engine_init` | 603 | name-medium | behaviour |   |
| `0x245128` | `stock_xc_irq_service_body` | 169 | name-low | looks like it |   |
| `0x2451d1` | `stock_xc_irq_service_thunk_0x77` | 15 | name-low | looks like it |   |
| `0x245b53` | `stock_wait_frame_edge` | 138 | name-medium | behaviour |   |
| `0x245bdd` | `stock_wait_vsync_edge_pair` | 117 | name-medium | behaviour |   |
| `0x245c52` | `stock_wait_engine1_flag_clear` | 84 | name-low | looks like it |   |
| `0x2498e1` | `stock_panel_power_off` | 190 | name-medium | behaviour |   |
| `0x2499e3` | `stock_panel_power_on` | 338 | name-medium | behaviour |   |
| `0x249f43` | `stock_pq_map_input_code` | 201 | name-medium | behaviour |   |
| `0x24a871` | `stock_pq_sram_y_write` | 458 | name-medium | its texts |   |
| `0x24aa3b` | `stock_pq_sram_c_write` | 465 | name-medium | its texts |   |
| `0x24ac0c` | `stock_pq_write_source_type` | 80 | name-medium | behaviour |   |
| `0x24ac5c` | `stock_pq_main_tabidx_lookup` | 45 | tested | see the header | `uint32_t (uint32_t type, uint32_t ip)` |
| `0x24ad1c` | `stock_pq_main_read_column` | 152 | name-medium | behaviour |   |
| `0x24adb4` | `stock_pq_main_set_info` | 29 | name-medium | behaviour |   |
| `0x24ae09` | `stock_pq_main_get_stride_byte` | 15 | tested | see the header | `uint32_t (uint32_t i)` |
| `0x24ae18` | `stock_pq_sram_write_dispatch_247618` | 369 | name-medium | its texts |   |
| `0x24af89` | `stock_pq_table_write_column` | 1,276 | name-medium | its texts |   |
| `0x24b485` | `stock_pq_main_load_tables` | 325 | name-medium | behaviour |   |
| `0x24b5ca` | `stock_pq_main_load_common_tables` | 297 | name-low | looks like it |   |
| `0x24b7e5` | `stock_pq_sram_write_dispatch_247fe5` | 369 | name-medium | its texts |   |
| `0x24b956` | `stock_pq_load_table_ex` | 1,276 | name-medium | its texts |   |
| `0x24be52` | `stock_pq_ex_load_tables` | 325 | name-low | looks like it |   |
| `0x24bf97` | `stock_pq_ex_load_common_tables` | 258 | name-low | looks like it |   |
| `0x24c0c6` | `stock_pq_table_fetch_shadow` | 131 | name-low | looks like it |   |
| `0x24c255` | `stock_pq_sram_write_dispatch_248a55` | 369 | name-medium | its texts |   |
| `0x24c3c6` | `stock_pq_load_table_main` | 1,276 | name-medium | its texts |   |
| `0x24c8c2` | `stock_pq_sub_load_tables` | 325 | name-low | looks like it |   |
| `0x24ca07` | `stock_pq_sub_load_common_tables` | 297 | name-low | looks like it |   |
| `0x24cc22` | `stock_pq_sram_write_dispatch_249422` | 369 | name-medium | its texts |   |
| `0x24cd93` | `stock_pq_load_table_sub_ex` | 1,276 | name-medium | its texts |   |
| `0x24d28f` | `stock_pq_sub_ex_load_tables` | 325 | name-low | looks like it |   |
| `0x24d3d4` | `stock_pq_sub_ex_load_common_tables` | 258 | name-low | looks like it |   |
| `0x24d4d6` | `stock_clamp_s32` | 16 | name-low | looks like it |   |
| `0x24d4e6` | `stock_max_s32` | 8 | name-low | looks like it |   |
| `0x24d506` | `stock_min_s32` | 8 | name-low | looks like it |   |
| `0x24d7e8` | `stock_detected_value_debounce` | 96 | name-low | looks like it |   |
| `0x24d848` | `stock_statistics_peak_position_filter_a` | 356 | name-low | looks like it |   |
| `0x24d9ac` | `stock_stat_bin_candidate_arbiter` | 634 | name-low | looks like it |   |
| `0x24dc26` | `stock_debounce_mode_value` | 96 | name-medium | behaviour |   |
| `0x24dc86` | `stock_statistics_peak_position_filter_b` | 356 | name-low | looks like it |   |
| `0x24ddea` | `stock_scene_change_detect_32bin` | 89 | name-medium | behaviour |   |
| `0x24de43` | `stock_adaptive_frame_config_set` | 13 | name-low | looks like it |   |
| `0x24de50` | `stock_read_32bin_statistics` | 1,490 | name-medium | behaviour |   |
| `0x24e467` | `stock_dbk_vwidth_detect_hw` | 1,179 | name-low | looks like it |   |
| `0x24e902` | `stock_dbk_vwidth_update` | 156 | name-medium | behaviour |   |
| `0x24e99e` | `stock_dbk_hwidth_detect_hw` | 2,076 | name-low | looks like it |   |
| `0x24f1ba` | `stock_dbk_hwidth_normalise_fallback` | 286 | name-medium | behaviour |   |
| `0x24f2d8` | `stock_stat_1a_dc_average` | 67 | name-medium | behaviour |   |
| `0x24f31b` | `stock_pq_stat_frame_count` | 39 | name-low | looks like it |   |
| `0x24f390` | `stock_pq_stat_read_22bit` | 109 | name-low | looks like it |   |
| `0x24f3fd` | `stock_pq_adaptive_enable_flags` | 36 | name-low | looks like it |   |
| `0x24f421` | `stock_sum_register_over_pipes` | 229 | name-low | looks like it |   |
| `0x24f506` | `stock_ports_sum_counters_0a30_0a34` | 49 | name-medium | behaviour |   |
| `0x24fcd2` | `stock_statistics_peak_window_select_b` | 1,235 | name-medium | behaviour |   |
| `0x2501a5` | `stock_statistics_peak_window_select` | 1,372 | name-medium | behaviour |   |
| `0x250701` | `stock_deblock_width_apply` | 69 | name-medium | behaviour |   |
| `0x250746` | `stock_dbk_hwidth_update` | 140 | name-medium | behaviour |   |
| `0x2507d2` | `stock_statistics_capture_step_bk60` | 237 | name-low | looks like it |   |
| `0x2508bf` | `stock_statistics_capture_step_bk0c` | 232 | name-low | looks like it |   |
| `0x2509a7` | `stock_dbk_frame_step` | 669 | name-medium | behaviour |   |
| `0x250c44` | `stock_adaptive_noise_level_step` | 761 | name-low | looks like it |   |
| `0x250f3d` | `stock_sdhd_detect_step` | 683 | name-low | looks like it |   |
| `0x2511e8` | `stock_adaptive_adjust_22_3c` | 216 | name-low | looks like it |   |
| `0x2512c0` | `stock_adaptive_motion_level_step` | 231 | name-low | looks like it |   |
| `0x2513a7` | `stock_xc_write_window_pipes` | 227 | name-medium | behaviour |   |
| `0x25148a` | `stock_adaptive_adjust_22_02_14` | 261 | name-low | looks like it |   |
| `0x2515a1` | `stock_adaptive_picture_frame_task` | 429 | name-low | looks like it |   |
| `0x25174e` | `stock_pq_get_window_src_type` | 18 | tested | see the header | `uint32_t (uint32_t w)` |
| `0x251760` | `stock_stub_return0_timing` | 4 | name-low | looks like it |   |
| `0x251764` | `stock_select_timing_mode_index` | 811 | name-low | looks like it |   |
| `0x251aa8` | `stock_window_sum_reg_over_odd_pipes` | 183 | name-medium | behaviour |   |
| `0x253233` | `stock_window_adaptive_frame_run` | 68 | name-medium | behaviour |   |
| `0x253277` | `stock_pq_deint_memformat_select` | 2,573 | name-medium | its texts |   |
| `0x253c84` | `stock_pq_main_ex_common_tables_init` | 2,061 | name-medium | its texts |   |
| `0x2544cb` | `stock_pq_table_info_init` | 850 | name-low | looks like it |   |
| `0x25481d` | `stock_pq_set_mode_info` | 891 | name-medium | its texts |   |
| `0x254b98` | `stock_pq_get_scaling_byte_a` | 56 | name-medium | behaviour |   |
| `0x254bd0` | `stock_pq_get_scaling_byte_b` | 68 | name-medium | behaviour |   |
| `0x254c14` | `stock_pq_get_stride_byte` | 56 | name-medium | behaviour |   |
| `0x254c4c` | `stock_pq_set_window_mode` | 85 | name-medium | behaviour |   |
| `0x254ca1` | `stock_pq_load_one_table` | 184 | name-medium | behaviour |   |
| `0x2553a3` | `stock_pq_init` | 294 | name-medium | its texts |   |
| `0x2554e7` | `stock_window_adaptive_periodic` | 538 | name-medium | behaviour |   |
| `0x255701` | `stock_window_pipe_mask_pair_resolve` | 662 | name-none | not recorded |   |
| `0x255b0a` | `stock_window_load_scaling_filters` | 509 | name-medium | behaviour |   |
| `0x255d07` | `stock_pq_window_load` | 887 | name-low | looks like it |   |
| `0x25fbff` | `stock_stub_return0_panel_restart` | 4 | name-low | looks like it |   |
| `0x261875` | `stock_sub_window_width_by_size` | 37 | name-low | looks like it |   |
| `0x26189a` | `stock_sub_window_height_by_size` | 37 | name-low | looks like it |   |
| `0x2618bf` | `stock_aspect_fit_window` | 211 | name-low | looks like it |   |
| `0x261b71` | `stock_display_layout_apply` | 1,152 | name-medium | behaviour |   |
| `0x261ff1` | `stock_window_move_rect` | 211 | name-low | looks like it |   |
| `0x2620c4` | `stock_window_bounce_step` | 224 | name-medium | behaviour |   |
| `0x2621a4` | `stock_window_set_source_rect` | 237 | name-low | looks like it |   |
| `0x262291` | `stock_display_layout_boot_init` | 133 | name-medium | behaviour |   |
| `0x262d17` | `stock_window_shrink_rect_percent` | 178 | name-medium | behaviour |   |
| `0x262dc9` | `stock_window_rect_aspect_fit_apply` | 436 | name-medium | looks like it |   |
| `0x262f7d` | `stock_window_select_color_format` | 675 | name-medium | behaviour |   |
| `0x2638a0` | `stock_init_input_signal_timeouts` | 197 | name-medium | behaviour |   |
| `0x26402a` | `stock_three_point_linear_map` | 75 | tested | see the header | `uint16_t (uint16_t x, uint16_t x0, uint16_t x1, uint16_t x2, uint16_t y0, uint16_t y1, uint16_t y2)` |
| `0x2640e2` | `stock_contrast_curve_a` | 85 | tested | see the header | `uint16_t (uint8_t v)` |
| `0x264137` | `stock_contrast_curve_b` | 85 | tested | see the header | `uint16_t (uint8_t v)` |
| `0x267946` | `stock_brightness_current_in_cal_modes` | 46 | name-medium | behaviour |   |
| `0x26af6b` | `stock_pip_edid_bank_and_replug` | 466 | name-low | looks like it |   |
| `0x26b13d` | `stock_apply_multiwindow_mode` | 539 | name-medium | behaviour |   |
| `0x26b445` | `stock_pip_video_swap` | 132 | name-medium | behaviour |   |
| `0x26b57b` | `stock_pip_vertical_position_percent` | 66 | name-medium | behaviour |   |
| `0x26b5bd` | `stock_pip_horizontal_position_percent` | 75 | name-medium | behaviour |   |
| `0x26b777` | `stock_pip_size_apply` | 405 | name-medium | behaviour |   |
| `0x26c450` | `stock_sharpness_apply` | 573 | name-medium | behaviour |   |
| `0x26c68d` | `stock_sharpness_apply_all_windows` | 125 | name-low | looks like it |   |
| `0x26c70a` | `stock_osd_sharpness_step` | 739 | name-medium | behaviour |   |
| `0x26cb7f` | `stock_smart_hdr_apply` | 538 | name-medium | behaviour |   |
| `0x26ce12` | `stock_response_time_apply` | 111 | name-medium | behaviour |   |
| `0x26dbcc` | `stock_reconfigure_main_window` | 73 | name-medium | behaviour |   |
| `0x27c28c` | `stock_reset_multiwindow_state` | 38 | name-medium | behaviour |   |
| `0x27de82` | `stock_backlight_set_hdr_mode` | 466 | name-medium | behaviour |   |
| `0x27e054` | `stock_backlight_thermal_fallback` | 408 | name-low | looks like it |   |
| `0x27e38f` | `stock_hdr_periodic_poster` | 1,168 | name-medium | behaviour |   |
| `0x27ece2` | `stock_backlight_out_to_level_q8` | 32 | tested | see the header | `uint16_t (uint32_t x)` |
| `0x27f878` | `stock_backlight_test_cycle_step` | 218 | name-low | looks like it |   |
| `0x280916` | `stock_factory_backlight_test_mode` | 430 | name-medium | behaviour |   |
| `0x280ac4` | `stock_backlight_zone_sweep_step` | 135 | name-medium | behaviour |   |
| `0x283344` | `stock_backlight_test_select` | 386 | name-medium | behaviour |   |
| `0x2a9008` | `stock_gop_set_v_stretch_checked` | 86 | name-medium | behaviour |   |
| `0x2a905e` | `stock_gop_set_h_stretch_checked` | 93 | name-low | looks like it |   |
| `0x2a9d83` | `stock_gop_adjust_fb_address` | 226 | name-low | looks like it |   |
| `0x2aa5b4` | `stock_gop_gwin_set_win_info` | 2,015 | name-low | looks like it |   |
| `0x2ad987` | `stock_gop_set_v_stretch` | 389 | name-medium | behaviour |   |
| `0x2adb0c` | `stock_gop_set_h_stretch` | 727 | name-low | looks like it |   |
| `0x2b0845` | `stock_menuload_reset` | 50 | name-medium | behaviour |   |
| `0x2b0877` | `stock_menuload_append_pair` | 75 | name-medium | behaviour |   |
| `0x2b09a9` | `stock_menuload_close_and_fire` | 147 | name-medium | behaviour |   |
| `0x2b0c5a` | `stock_menuload_is_empty_and_idle` | 60 | name-medium | behaviour |   |
| `0x2b0c9e` | `stock_menuload_push_with_bank` | 243 | name-low | looks like it |   |
| `0x2b0e5a` | `stock_menuload_queue_word` | 234 | name-medium | behaviour |   |
| `0x2b0f54` | `stock_menuload_write_register` | 354 | name-low | looks like it |   |
| `0x2b1165` | `stock_menuload_bank_select_mask` | 7 | name-low | looks like it |   |
| `0x2b122c` | `stock_menuload_set_flag` | 34 | name-medium | behaviour |   |
| `0x2b1546` | `stock_menuload_bank_supported` | 72 | name-low | looks like it |   |
| `0x2b158e` | `stock_menuload_bank_code` | 68 | tested | see the header | `uint32_t (uint32_t r)` |
| `0x2b15f8` | `stock_menuload_reset_engines` | 109 | name-medium | behaviour |   |
| `0x2b1665` | `stock_menuload_clear_bank_bytes` | 71 | name-medium | behaviour |   |
| `0x2b16ac` | `stock_menuload_select_banks` | 39 | name-medium | behaviour |   |
| `0x2b16d3` | `stock_menuload_set_bit1_2f28` | 33 | name-medium | behaviour |   |
| `0x2b16f4` | `stock_menuload_set_count` | 17 | name-medium | behaviour |   |
| `0x2b1705` | `stock_menuload_engine_config` | 77 | name-medium | behaviour |   |
| `0x2b1752` | `stock_menuload_set_bit12_2f20` | 39 | name-medium | behaviour |   |
| `0x2b1779` | `stock_menuload_set_bit13` | 39 | name-medium | behaviour |   |
| `0x2b17a0` | `stock_menuload_set_2f04_low` | 22 | name-medium | behaviour |   |
| `0x2b17b6` | `stock_menuload_set_trigger` | 39 | name-medium | behaviour |   |
| `0x2b17dd` | `stock_menuload_set_buffer_address` | 60 | name-medium | behaviour |   |
| `0x2b1819` | `stock_menuload_set_length` | 13 | name-medium | behaviour |   |
| `0x2b1826` | `stock_menuload_get_trigger_bit` | 29 | tested | see the header | `uint32_t (void)` |
| `0x2b30bd` | `stock_colour_record_effective_gains_compute` | 96 | name-low | looks like it |   |
| `0x2b3132` | `stock_window_rgb_gain_apply_masters` | 96 | name-low | looks like it |   |
| `0x2b3862` | `stock_window_rgb_offset_regs_write` | 232 | name-medium | behaviour |   |
| `0x2b7649` | `stock_window0_width_aligned4` | 19 | tested | see the header | `uint32_t (void)` |
| `0x2b765c` | `stock_window0_capture_height` | 59 | name-medium | behaviour |   |
| `0x2ba33d` | `stock_win_lane_bit0` | 5 | name-low | looks like it |   |
| `0x2da4c4` | `stock_dlc_set_limited_range_flag` | 37 | name-medium | behaviour |   |
| `0x2da4f3` | `stock_dynamic_dimmer_limits_set` | 92 | name-low | looks like it |   |
| `0x2da8b0` | `stock_dlc_init_pixel_threshold` | 513 | name-low | looks like it |   |
| `0x2daab1` | `stock_frame_is_black` | 214 | name-medium | behaviour |   |
| `0x2dab87` | `stock_dynamic_dimming_step` | 821 | name-medium | behaviour |   |
| `0x2db328` | `stock_dynamic_dimming_manager` | 392 | name-medium | behaviour |   |
| `0x2dbac4` | `stock_ld_ctx_set_byte_01` | 13 | name-medium | behaviour |   |
| `0x2dbad1` | `stock_ld_ctx_region_len_set` | 13 | name-low | looks like it |   |
| `0x2dbade` | `stock_ld_ctx_region_len_get` | 13 | name-low | looks like it |   |
| `0x2dbaeb` | `stock_ld_ctx_dram_start_set` | 13 | name-low | looks like it |   |
| `0x2dbaf8` | `stock_ld_ctx_dram_start_get` | 13 | name-low | looks like it |   |
| `0x2dbb05` | `stock_ld_ctx_set_word_0x18` | 13 | name-medium | behaviour |   |
| `0x2dbb12` | `stock_ld_ctx_get_word_0x18` | 13 | name-medium | behaviour |   |
| `0x2dbb1f` | `stock_ld_dram_base` | 126 | name-low | looks like it |   |
| `0x2dbb9d` | `stock_ld_temporal_strength` | 34 | tested | see the header | `uint32_t (uint32_t k, uint32_t lo, uint32_t hi, uint32_t x)` |
| `0x2dbbbf` | `stock_ld_run_init_callback` | 29 | name-medium | behaviour |   |
| `0x2dbbe6` | `stock_ld_led_buffer_ptr` | 27 | name-low | looks like it |   |
| `0x2dbc01` | `stock_ld_apply_curve` | 129 | exercised | see the header | `void (uint16_t *zones, const uint8_t *curve)` |
| `0x2dbc82` | `stock_ld_zone_histogram` | 114 | name-low | looks like it |   |
| `0x2dbcf4` | `stock_ld_read_statistics_element` | 135 | name-low | looks like it |   |
| `0x2dbd7b` | `stock_ld_write_ldb` | 1,687 | name-low | looks like it |   |
| `0x2dc412` | `stock_ld_read_statistics` | 593 | exercised | see the header | `void (uint16_t *pack)` |
| `0x2dc663` | `stock_ld_spatial_filter` | 2,061 | exercised | see the header | `void (const uint16_t *in_zones, uint16_t *out_zones)` |
| `0x2dce70` | `stock_ld_temporal_filter` | 466 | exercised | see the header | `void (const uint16_t *zones, uint16_t *previous)` |
| `0x2dd042` | `stock_ld_downscale` | 1,205 | exercised | see the header | `void (uint16_t *pack, uint16_t *zones)` |
| `0x2dd4f7` | `stock_ld_curve_peek_poke` | 117 | name-low | looks like it |   |
| `0x2dd56c` | `stock_ld_global_strength` | 136 | exercised | see the header | `void (uint16_t *led)` |
| `0x2dd5f4` | `stock_ld_dimming_strength` | 134 | exercised | see the header | `void (uint16_t *zones)` |
| `0x2dd67a` | `stock_ld_overrides_and_split` | 1,158 | exercised | see the header | `void (const uint16_t *zones, uint16_t *led, uint8_t *bytes)` |
| `0x2ddb00` | `stock_ld_config_to_registers` | 366 | name-low | looks like it |   |
| `0x2ddc6e` | `stock_ld_setup_grid_buffers` | 2,004 | name-medium | its texts |   |
| `0x2de442` | `stock_ld_setup_statistics` | 260 | name-low | looks like it |   |
| `0x2de546` | `stock_ld_load_edge2d_table` | 427 | name-medium | its texts |   |
| `0x2de6f1` | `stock_ld_load_compensation_lut_4e` | 78 | name-low | looks like it |   |
| `0x2de73f` | `stock_ld_load_compensation_lut` | 78 | name-low | looks like it |   |
| `0x2de78d` | `stock_ld_setup` | 337 | name-medium | behaviour |   |
| `0x2de8de` | `stock_ld_frame_routine` | 593 | name-low | looks like it |   |

## Video timing

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x20e084` | `stock_output_stage_phy_trim_write` | 541 | name-none | not recorded |   |
| `0x214071` | `stock_panel_dp_tx_port2_init` | 22 | name-medium | behaviour |   |
| `0x214087` | `stock_panel_dp_wait_hpd_and_train` | 102 | name-medium | behaviour |   |
| `0x21b9d1` | `stock_panel_dp_tx_open` | 51 | name-medium | behaviour |   |
| `0x21ba04` | `stock_frame_type_map_to_0_4` | 25 | tested | see the header | `uint32_t (uint32_t v)` |
| `0x21ba33` | `stock_panel_dp_hpd_event_pending` | 74 | name-medium | behaviour |   |
| `0x21ba7d` | `stock_panel_dp_hpd_level` | 48 | name-low | looks like it |   |
| `0x21baad` | `stock_dp_tx_set_drive_param_a` | 42 | name-medium | behaviour |   |
| `0x21bb55` | `stock_panel_dp_tx_set_link_levels` | 158 | name-medium | behaviour |   |
| `0x21bbf3` | `stock_dp_tx_port_map_dispatch` | 41 | name-medium | behaviour |   |
| `0x21bc78` | `stock_panel_dp_aux_write` | 312 | name-low | looks like it |   |
| `0x21bdb0` | `stock_panel_dp_aux_transaction_noreply` | 221 | name-medium | behaviour |   |
| `0x21be8d` | `stock_panel_dp_aux_read` | 329 | name-low | looks like it |   |
| `0x21bfd6` | `stock_panel_dp_link_training` | 1,581 | name-medium | behaviour |   |
| `0x21c603` | `stock_panel_dp_link_status_ok` | 68 | name-medium | behaviour |   |
| `0x21c647` | `stock_panel_dp_irq_service` | 191 | name-medium | behaviour |   |
| `0x21c706` | `stock_panel_dp_irq_service_alt` | 183 | name-medium | behaviour |   |
| `0x21c7bd` | `stock_panel_dp_irq_dispatch` | 30 | name-medium | behaviour |   |
| `0x21c7db` | `stock_dp_tx_main_link_init` | 64 | name-medium | behaviour |   |
| `0x21c81b` | `stock_panel_dp_tx_port_init` | 114 | name-medium | behaviour |   |
| `0x21c88d` | `stock_panel_dp_tx_init` | 66 | name-medium | behaviour |   |
| `0x21ca03` | `stock_panel_dptx_pattern_regs_fill` | 127 | name-medium | behaviour |   |
| `0x21cb20` | `stock_panel_dp_tx_hbr3_tune` | 104 | name-medium | behaviour |   |
| `0x21cb88` | `stock_panel_dp_hpd_irq_reset` | 160 | name-medium | behaviour |   |
| `0x21cc28` | `stock_dp_tx_all_reset_pulse` | 390 | name-medium | behaviour |   |
| `0x21cdae` | `stock_dp_tx_reg_bit2_assign` | 39 | name-medium | behaviour |   |
| `0x21cddb` | `stock_dp_tx_set_lane_count` | 71 | name-medium | behaviour |   |
| `0x21ce22` | `stock_dp_tx_set_bit_113000_4` | 42 | name-medium | behaviour |   |
| `0x21ce7d` | `stock_dp_tx_clear_bit_11301d_3` | 24 | name-medium | behaviour |   |
| `0x21ce95` | `stock_panel_dptx_block_1130_init` | 284 | name-medium | behaviour |   |
| `0x21cfb1` | `stock_dp_tx_set_11301a_fields` | 62 | name-medium | behaviour |   |
| `0x21cfef` | `stock_panel_dptx_rate_synth_nominal` | 331 | name-medium | behaviour |   |
| `0x21d13a` | `stock_panel_dptx_rate_synth_ssc` | 421 | name-medium | behaviour |   |
| `0x21d2df` | `stock_panel_dptx_rate_divider_set` | 353 | name-medium | behaviour |   |
| `0x21d4d0` | `stock_panel_dp_tx_trim_read` | 364 | name-medium | behaviour |   |
| `0x21d674` | `stock_dp_aux_tx_status_bit6` | 33 | name-medium | behaviour |   |
| `0x21d6ce` | `stock_panel_dp_aux_reply_status_read` | 30 | name-medium | behaviour |   |
| `0x21d728` | `stock_dp_aux_tx_trim_read` | 104 | name-medium | behaviour |   |
| `0x21d790` | `stock_panel_dp_status_read_port` | 76 | name-medium | behaviour |   |
| `0x21d7dc` | `stock_panel_dptx_hpd_raw` | 60 | name-medium | behaviour |   |
| `0x21d818` | `stock_panel_dp_status_read` | 74 | name-low | looks like it |   |
| `0x21db7c` | `stock_panel_dp_tx_training_pattern_set` ‡ | 286 | name-medium | behaviour |   |
| `0x21dd7f` | `stock_dp_aux_tx_start_write` ‡ | 70 | name-medium | behaviour |   |
| `0x21ddc5` | `stock_dp_aux_tx_push_byte` ‡ | 20 | name-medium | behaviour |   |
| `0x21ddd9` | `stock_dp_aux_tx_set_write_request` ‡ | 111 | name-medium | behaviour |   |
| `0x21de48` | `stock_dp_aux_tx_write_one_byte` ‡ | 198 | name-low | looks like it |   |
| `0x21df30` | `stock_dp_aux_tx_fifo_clear` | 17 | name-medium | behaviour |   |
| `0x21dfee` | `stock_dp_aux_tx_clear_status` | 18 | name-medium | behaviour |   |
| `0x21e000` | `stock_dp_aux_tx_hw_init` | 264 | name-medium | behaviour |   |
| `0x21e108` | `stock_panel_dp_tx_bank1106_init` | 153 | name-medium | behaviour |   |
| `0x21e1a1` | `stock_dp_tx_port_block_111a_init` | 389 | name-medium | behaviour |   |
| `0x21e36b` | `stock_dp_aux_tx_reset_fields` | 100 | name-medium | behaviour |   |
| `0x21e40e` | `stock_panel_dp_irq_ack_a` | 125 | name-medium | behaviour |   |
| `0x21e48b` | `stock_panel_dp_irq_ack_b` | 122 | name-medium | behaviour |   |
| `0x21e5fe` | `stock_panel_output_phy_block_init` ‡ | 571 | name-medium | behaviour |   |
| `0x21f1e9` | `stock_output_pll_bits76_set` | 119 | name-medium | behaviour |   |
| `0x21f9f2` | `stock_output_clock_bit_122266_3` | 28 | name-medium | behaviour |   |
| `0x2204bc` | `stock_pipe_input_fine_period_flag` ‡ | 89 | name-low | looks like it |   |
| `0x220679` | `stock_capture_read_reg_0c` ‡ | 35 | name-medium | behaviour |   |
| `0x2206f9` | `stock_capture_span_24_28` ‡ | 46 | tested | see the header | `uint32_t (uint32_t pipe)` |
| `0x220792` | `stock_capture_total_area_minus_1` ‡ | 122 | name-low | looks like it |   |
| `0x22098a` | `stock_aux_pll_ssc_set` | 374 | name-medium | behaviour |   |
| `0x220b00` | `stock_aux_pll_init` | 162 | name-medium | behaviour |   |
| `0x221499` | `stock_output_phy_clock_mode_set` | 655 | name-none | not recorded |   |
| `0x221b5e` | `stock_capture_active_width` | 149 | name-low | looks like it |   |
| `0x221bf3` | `stock_capture_h_period` | 221 | name-medium | behaviour |   |
| `0x221cd0` | `stock_capture_source_not_ready` | 142 | name-medium | behaviour |   |
| `0x221d5e` | `stock_capture_v_total` | 59 | tested | see the header | `uint32_t (uint32_t pipe)` |
| `0x221d99` | `stock_output_lock_freq_only_set` | 606 | name-medium | behaviour |   |
| `0x222366` | `stock_output_frc_ratio_set` | 526 | name-medium | behaviour |   |
| `0x222e2b` | `stock_output_pll_ssc_set` | 436 | name-medium | behaviour |   |
| `0x222fdf` | `stock_output_pll_seed_from_input_period` | 590 | name-medium | behaviour |   |
| `0x22322d` | `stock_output_pixel_clock_set` | 449 | name-medium | behaviour |   |
| `0x2233ee` | `stock_output_frame_sync_set_mode` | 3,232 | name-low | looks like it |   |
| `0x22408e` | `stock_window_frame_sync_freerun` | 53 | name-medium | behaviour |   |
| `0x2244e9` | `stock_pipe_line_overflow` | 52 | name-low | looks like it |   |
| `0x2245bf` | `stock_window_active_count` | 65 | name-medium | behaviour |   |
| `0x22513c` | `stock_pipe_set_scaler_field_6c` | 106 | name-medium | behaviour |   |
| `0x2251a6` | `stock_pipe_set_scaler_field_6e` | 103 | name-medium | behaviour |   |
| `0x225f03` | `stock_window_split_two_pipes` | 1,023 | name-low | looks like it |   |
| `0x22801f` | `stock_window_framebuffer_regs_program` | 4,034 | name-low | looks like it |   |
| `0x228fe1` | `stock_pipe_scale_ratio_regs_program` | 3,790 | name-low | looks like it |   |
| `0x229eaf` | `stock_window_needs_two_pipes` | 225 | name-medium | behaviour |   |
| `0x22a37c` | `stock_window_path_setup` | 3,013 | name-medium | behaviour |   |
| `0x22b906` | `stock_window_path_setup_with_extra_arg` | 2,899 | name-low | looks like it |   |
| `0x22eb4d` | `stock_window_records_init` | 290 | name-medium | behaviour |   |
| `0x22ec6f` | `stock_pipe_capture_scaler_regs_program` | 13,972 | name-medium | behaviour |   |
| `0x23ecf5` | `stock_port_wait_status_bits` | 202 | name-medium | behaviour |   |
| `0x23ee1f` | `stock_input_special_timing_quirk` | 479 | name-medium | behaviour |   |
| `0x23effe` | `stock_capture_read_reg_45` | 67 | name-medium | behaviour |   |
| `0x23f041` | `stock_input_signal_status_flags` | 415 | name-low | looks like it |   |
| `0x2416b5` | `stock_all_windows_freerun` | 38 | tested | see the header | `uint32_t (void)` |
| `0x2416db` | `stock_output_timing_clock_init` | 70 | name-medium | behaviour |   |
| `0x2417f8` | `stock_window_frame_sync_select` | 346 | name-medium | behaviour |   |
| `0x242c96` | `stock_window_set_byte_34` | 21 | tested | see the header | `uint32_t (uint32_t w, uint32_t v)` |
| `0x242ece` | `stock_input_table_set_words_14_16` | 24 | name-low | looks like it |   |
| `0x242f4b` | `stock_window_input_get_word_40` | 40 | name-low | looks like it |   |
| `0x243433` | `stock_capture12_signal_present` | 104 | name-medium | behaviour |   |
| `0x24445c` | `stock_source_vrr_active` | 106 | name-medium | behaviour |   |
| `0x2456b0` | `stock_panel_clear_902f28_bit4` | 16 | name-medium | behaviour |   |
| `0x245cac` | `stock_input_mode_get_word_4` | 40 | name-low | looks like it |   |
| `0x245cd4` | `stock_input_mode_capture_offset_b` | 32 | name-medium | behaviour |   |
| `0x245d3c` | `stock_input_mode_is_in_group_7_18` | 27 | name-low | looks like it |   |
| `0x245d57` | `stock_window_multi_in_mode_detect` | 2,548 | name-medium | its texts |   |
| `0x251b5f` | `stock_window_adaptive_filter_run` | 5,844 | name-low | looks like it |   |
| `0x261aa3` | `stock_input_use_mode_table_size` | 206 | name-medium | behaviour |   |
| `0x262316` | `stock_windows_check_format_change` | 297 | name-medium | behaviour |   |
