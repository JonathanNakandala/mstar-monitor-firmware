# Functions: inputs and control messages

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Inputs

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x20f66a` | `stock_source_index_by_port_id` | 53 | name-low | looks like it |   |
| `0x211429` | `stock_port_id_to_bit` | 62 | name-low | looks like it |   |
| `0x211467` | `stock_port_flags_to_port_kind` | 82 | name-low | looks like it |   |
| `0x2114b9` | `stock_port_class_masks_any` | 31 | name-medium | behaviour |   |
| `0x211749` | `stock_dp_port_link_trained` | 56 | name-low | looks like it |   |
| `0x211873` | `stock_source_freesync_active` | 112 | name-low | looks like it |   |
| `0x2118e3` | `stock_dp_only_call_0x20fdef` | 56 | name-low | looks like it |   |
| `0x21191b` | `stock_dp_only_call_0x20f98f` | 56 | name-low | looks like it |   |
| `0x21198b` | `stock_dp_port_get_u16_pair` | 74 | name-low | looks like it |   |
| `0x211b90` | `stock_port_signal_ready_by_class` | 43 | name-medium | behaviour |   |
| `0x211dbc` | `stock_port_capability_by_class` | 129 | name-medium | behaviour |   |
| `0x211e3d` | `stock_port_signal_class_get` | 142 | name-medium | behaviour |   |
| `0x211ecb` | `stock_hdmi_packet_get` | 246 | name-medium | behaviour |   |
| `0x21201a` | `stock_port_info_build` | 118 | name-low | looks like it |   |
| `0x2120e4` | `stock_port_register_and_activate` | 450 | name-medium | behaviour |   |
| `0x21266d` | `stock_port_route_hdmi` | 64 | name-medium | behaviour |   |
| `0x2126ad` | `stock_port_route_alt` | 56 | name-medium | behaviour |   |
| `0x2126e5` | `stock_input_port_switch` | 129 | name-medium | behaviour |   |
| `0x212766` | `stock_hdmi_port_status_clear_bit17_only` | 17 | name-low | looks like it |   |
| `0x212882` | `stock_input_poll_tick` | 69 | name-medium | behaviour |   |
| `0x212a58` | `stock_edid_table_select_and_load` | 143 | name-medium | behaviour |   |
| `0x212bce` | `stock_port_index_clamp` | 36 | name-low | looks like it |   |
| `0x212c20` | `stock_port_stub_zero` | 20 | name-medium | behaviour |   |
| `0x212da5` | `stock_input_id_to_port_index` | 28 | name-low | looks like it |   |
| `0x212dc1` | `stock_dp_vsc_colorimetry_map` | 220 | name-medium | behaviour |   |
| `0x212ee6` | `stock_port_record_byte36_get` | 35 | tested | see the header | `uint32_t (uint32_t id)` |
| `0x212f09` | `stock_port_record_byte37_get` | 35 | name-low | looks like it |   |
| `0x212f2c` | `stock_port_record_byte39_get` | 35 | name-low | looks like it |   |
| `0x212f4f` | `stock_port_record_byte3a_get` | 35 | name-low | looks like it |   |
| `0x212f98` | `stock_port_record_packet_ff_get` | 52 | name-medium | behaviour |   |
| `0x212fcc` | `stock_port_record_halfword64_low2_set` | 47 | tested | see the header | `uint32_t (uint32_t id)` |
| `0x213037` | `stock_port_timing_is_interlaced_like` | 115 | name-low | looks like it |   |
| `0x2130aa` | `stock_port_record_mode_is_4_or_5` | 49 | name-low | looks like it |   |
| `0x2130db` | `stock_port_record_mode_is_5` | 44 | name-low | looks like it |   |
| `0x2132be` | `stock_dp_port_msa_timing_capture` | 266 | name-medium | behaviour |   |
| `0x213541` | `stock_dp_port_dpcd_revision_select` | 24 | name-medium | behaviour |   |
| `0x213579` | `stock_port_wait_counter_change` | 118 | name-medium | behaviour |   |
| `0x213623` | `stock_port_hdmi_rx_enable` | 104 | name-medium | behaviour |   |
| `0x213772` | `stock_dprx_init_ports` | 264 | name-medium | its texts |   |
| `0x213a34` | `stock_port_status_read_and_notify` | 113 | name-low | looks like it |   |
| `0x213aa9` | `stock_dprx_colour_format_decode` | 607 | name-medium | behaviour |   |
| `0x213d60` | `stock_hdmi_port_reg11c2_bit0_by_input` | 16 | name-low | looks like it |   |
| `0x213d70` | `stock_dp_sink_sleep_watch` | 516 | name-medium | behaviour |   |
| `0x21400c` | `stock_port_timing_capture_all` | 83 | name-medium | behaviour |   |
| `0x214109` | `stock_mode_const_selector_200_400_600_b` | 31 | name-medium | behaviour |   |
| `0x214147` | `stock_mode_const_selector_800_b00_300` | 31 | name-medium | behaviour |   |
| `0x214166` | `stock_mode_const_selector_200_400_600_a` | 31 | name-medium | behaviour |   |
| `0x214185` | `stock_port_reg_offset_180f` | 31 | name-medium | behaviour |   |
| `0x214295` | `stock_port_pixel_mode_class` | 16 | name-low | looks like it |   |
| `0x2142f3` | `stock_dprx_11c5_bit7_set` | 20 | name-medium | behaviour |   |
| `0x214307` | `stock_dprx_1d1f_bit4_pulse` | 50 | tested | see the header | `void (uint32_t port)` |
| `0x214339` | `stock_dprx_1103_bit6_set` | 36 | name-medium | behaviour |   |
| `0x21435d` | `stock_dprx_c4_bit6_from_mask` | 131 | name-medium | behaviour |   |
| `0x2143e0` | `stock_dprx_ports_enable` | 113 | name-medium | behaviour |   |
| `0x214451` | `stock_dprx_163f68_port_bit` | 41 | name-medium | behaviour |   |
| `0x21463b` | `stock_hdmi_port_bit3_assign` | 42 | name-medium | behaviour |   |
| `0x214665` | `stock_hdmi_audio_clock_set` | 252 | name-medium | behaviour |   |
| `0x214761` | `stock_hdmi_rx_reset_status` † | 94 | name-medium | behaviour |   |
| `0x214caf` | `stock_edid_port_bit7_set` | 124 | name-medium | behaviour |   |
| `0x214d2b` | `stock_edid_port_bit5_set` | 124 | name-low | looks like it |   |
| `0x214f2e` | `stock_dprx_dpcd_write` | 126 | name-medium | behaviour |   |
| `0x214fac` | `stock_dprx_sink_id_write` | 132 | name-medium | behaviour |   |
| `0x215030` | `stock_dprx_capability_set` | 316 | name-medium | behaviour |   |
| `0x215470` | `stock_dprx_packet_spd_read` | 127 | name-medium | behaviour |   |
| `0x21552a` | `stock_dprx_vsc_db16_18_read` | 124 | name-medium | behaviour |   |
| `0x2155a6` | `stock_dprx_msa_misc_read` | 61 | name-medium | behaviour |   |
| `0x21564b` | `stock_dprx_packet_hdr_read` | 153 | name-medium | behaviour |   |
| `0x21574a` | `stock_dprx_161d19_bit4_get` | 30 | name-medium | behaviour |   |
| `0x215768` | `stock_dp_rx_timing_ignore_bit` | 35 | name-medium | behaviour |   |
| `0x2157bf` | `stock_dprx_link_rate_get` | 40 | name-medium | behaviour |   |
| `0x215992` | `stock_hdmi_port_event_test_clear` | 67 | name-medium | behaviour |   |
| `0x215a2e` | `stock_hdmi_rx_clock_ratio40_get` | 34 | name-medium | behaviour |   |
| `0x215a50` | `stock_hdmi_avi_pixel_repetition_get` † | 95 | name-medium | behaviour |   |
| `0x215aaf` | `stock_hdmi_gcp_color_depth_get` † | 91 | name-medium | behaviour |   |
| `0x215b70` | `stock_hdmi_avi_itc_get` † | 40 | name-medium | behaviour |   |
| `0x215b98` | `stock_hdmi_avi_colorimetry_decode` † | 333 | name-low | looks like it |   |
| `0x215ce5` | `stock_hdmi_status_clock_big_change_take` | 101 | name-medium | behaviour |   |
| `0x215d4a` | `stock_hdmi_status_bit2_take` | 72 | name-medium | behaviour |   |
| `0x215d92` | `stock_hdmi_status_no_input_clock_take` | 72 | name-medium | behaviour |   |
| `0x215e5e` | `stock_hdmi_de_stable_check` | 63 | name-medium | behaviour |   |
| `0x215e9d` | `stock_hdmi_status_173008_take` † | 56 | name-medium | behaviour |   |
| `0x215ef1` | `stock_hdmi_status_bit7_take` | 85 | name-medium | behaviour |   |
| `0x2161dd` | `stock_edid_sram_byte_write` | 70 | name-medium | behaviour |   |
| `0x216562` | `stock_dprx_port_events_init` | 86 | name-medium | behaviour |   |
| `0x2165b8` | `stock_dprx_reg_2702_read` | 27 | name-medium | behaviour |   |
| `0x2165d3` | `stock_dp_msa_field_read` | 116 | name-medium | behaviour |   |
| `0x216800` | `stock_dp_stream_pixel_clock_get` | 170 | name-medium | behaviour |   |
| `0x2168aa` | `stock_dp_lanes_trained` | 123 | name-medium | behaviour |   |
| `0x216925` | `stock_dp_edid_sram_write` | 409 | name-medium | behaviour |   |
| `0x216abe` | `stock_edid_port_load` | 488 | name-medium | behaviour |   |
| `0x216ca6` | `stock_hdmi_port_timing_read` † | 145 | name-medium | behaviour |   |
| `0x216daf` | `stock_hdmi_port_pair_match_check` | 207 | name-medium | behaviour |   |
| `0x216e7e` | `stock_hdmi_port_status_173002_read` † | 28 | name-medium | behaviour |   |
| `0x217026` | `stock_hdmi_port_events_take` † | 169 | name-medium | behaviour |   |
| `0x2170cf` | `stock_hdmi_port_status_clear` † | 761 | name-low | looks like it |   |
| `0x2173c8` | `stock_hdmi_rx_common_init` | 214 | name-medium | behaviour |   |
| `0x21755e` | `stock_dprx_ad_bit4_set` | 92 | name-medium | behaviour |   |
| `0x2175ba` | `stock_rx_input_mux_select` | 397 | name-medium | behaviour |   |
| `0x217747` | `stock_dprx_port_phy_init` | 293 | name-medium | its texts |   |
| `0x21786c` | `stock_dprx_analog_trim_apply` | 339 | name-medium | behaviour |   |
| `0x217ddd` | `stock_hdmi_phy_rate_class_apply` † | 541 | name-medium | behaviour |   |
| `0x21807c` | `stock_hdmi_clock_stable_event_take` † | 67 | name-medium | behaviour |   |
| `0x2180d8` | `stock_hdmi_tmds_clock_measure` † | 110 | name-medium | behaviour |   |
| `0x218299` | `stock_hdmi_rx_port_pair_route` † | 1,257 | name-low | looks like it |   |
| `0x218782` | `stock_hdmi_rx_port_enable` ‡ | 193 | name-medium | behaviour |   |
| `0x218921` | `stock_hdmi_phy_lane_codes_set` †‡ | 80 | name-medium | behaviour |   |
| `0x218971` | `stock_hdmi_phy_mode_set` †‡ | 182 | name-medium | behaviour |   |
| `0x218aef` | `stock_hdmi_phy_set_rate_bits` †‡ | 381 | name-medium | behaviour |   |
| `0x218c6c` | `stock_hdmi_phy_eq_set_load` †‡ | 602 | name-medium | behaviour |   |
| `0x218ec6` | `stock_hdmi_scdc_reg_write` | 136 | name-medium | behaviour |   |
| `0x218f4e` | `stock_hdmi_scdc_clear` | 114 | name-low | looks like it |   |
| `0x218fc0` | `stock_hdmi_port_hpd_enable_set` ‡ | 370 | name-medium | behaviour |   |
| `0x2191f9` | `stock_hdmi_phy_lock_state_machine` | 477 | name-medium | behaviour |   |
| `0x2193d6` | `stock_hdmi_rx_event_block_init` † | 256 | name-medium | behaviour |   |
| `0x219577` | `stock_hdmi_rx_event_collect_ack` † | 614 | name-medium | behaviour |   |
| `0x2197dd` | `stock_hdmi_rx_phy_init_all_ports` | 332 | name-medium | behaviour |   |
| `0x219929` | `stock_hdmi_rx_port_regs_program` | 2,726 | name-none | not recorded |   |
| `0x21a3d3` | `stock_hdmi_phy_recovery_step` | 305 | name-medium | behaviour |   |
| `0x21a504` | `stock_hdmi_phy_rate_tracking_step` | 345 | name-low | looks like it |   |
| `0x21a65d` | `stock_hdmi_receiver_reenable` | 222 | name-medium | behaviour |   |
| `0x21a73b` | `stock_hdmi_port_error_reset` † | 35 | name-medium | behaviour |   |
| `0x21abc8` | `stock_hdmi_packet_content_read` † | 1,166 | name-low | looks like it |   |
| `0x21b056` | `stock_hdmi_freesync_spd_apply` | 155 | name-medium | behaviour |   |
| `0x21b0f1` | `stock_hdmi_port_signal_reset` | 113 | name-low | looks like it |   |
| `0x21ed27` | `stock_port_type_reg_130x04_write` | 133 | name-medium | behaviour |   |
| `0x22047d` | `stock_pipe_input_status_bit6_read` ‡ | 34 | name-medium | behaviour |   |
| `0x220727` | `stock_capture_reg_2a_read_adjusted` ‡ | 78 | name-low | looks like it |   |
| `0x2217e2` | `stock_input_port_frontend_config` | 711 | name-medium | behaviour |   |
| `0x221aa9` | `stock_input_blocks_init` | 181 | name-medium | behaviour |   |
| `0x224928` | `stock_source_first_free_slot` | 61 | name-medium | behaviour |   |
| `0x224c19` | `stock_window_input_mux_setup` | 1,315 | name-medium | behaviour |   |
| `0x232848` | `stock_hdmi_port_rx_index_get` | 29 | name-low | looks like it |   |
| `0x232865` | `stock_hdmi_port_kind4_pkt_bits56` | 41 | name-low | looks like it |   |
| `0x232d14` | `stock_port_pin_is_asserted` | 43 | name-medium | behaviour |   |
| `0x232d4f` | `stock_hdmi_infoframe_get_if_received` | 363 | name-medium | behaviour |   |
| `0x2334bb` | `stock_hdmi_status_poll_step_b` | 457 | name-low | looks like it |   |
| `0x233825` | `stock_hdmi_packet_monitor_step` | 787 | name-medium | behaviour |   |
| `0x23e47e` | `stock_hdmi_signal_state_code_get` | 247 | name-medium | behaviour |   |
| `0x23ecc4` | `stock_source_master_pipe_reg_read` | 49 | name-medium | behaviour |   |
| `0x23f1e0` | `stock_input_timing_changed` | 721 | name-low | looks like it |   |
| `0x23f4b1` | `stock_window_signal_status_update` | 483 | name-medium | behaviour |   |
| `0x23f694` | `stock_window_signal_reset` | 825 | name-low | looks like it |   |
| `0x23fb1e` | `stock_window_signal_event_step_b` | 1,441 | name-low | looks like it |   |
| `0x2400bf` | `stock_window_input_scan_step_a` | 1,489 | name-low | looks like it |   |
| `0x242f73` | `stock_source_record_flags17_get` | 30 | name-low | looks like it |   |
| `0x242fac` | `stock_source_set_state_and_pipes` | 80 | tested | see the header | `void (uint32_t src, uint32_t state)` |
| `0x2432a6` | `stock_source_group_set` | 307 | name-low | looks like it |   |
| `0x24349b` | `stock_window_select_set` | 131 | name-medium | behaviour |   |
| `0x243728` | `stock_window_port_signal_present` | 48 | name-medium | behaviour |   |
| `0x262451` | `stock_window_input_source_change_apply` | 1,768 | name-medium | looks like it |   |
| `0x263627` | `stock_window_signal_wait_count_choose` | 633 | name-medium | behaviour |   |
| `0x266bb5` | `stock_window_signal_ready` | 78 | name-low | looks like it |   |
| `0x26718c` | `stock_windows_any_signal_flag_c` | 88 | name-low | looks like it |   |
| `0x2671e4` | `stock_window_pair_source_flags_pack` | 178 | name-low | looks like it |   |
| `0x267e2f` | `stock_all_windows_have_signal` | 411 | name-medium | behaviour |   |
| `0x27c346` | `stock_source_class_flags_ok` | 125 | name-low | looks like it |   |
| `0x27dc19` | `stock_window_input_switch_timeout_step` | 478 | name-none | not recorded |   |
| `0x27de38` | `stock_notify_all_ports_on` | 50 | name-medium | behaviour |   |
| `0x27ed02` | `stock_edid_program_hw_allowed` | 29 | name-medium | behaviour |   |
| `0x27ed1f` | `stock_edid_slot_is_programmable` | 24 | name-low | looks like it |   |
| `0x27ed37` | `stock_edid_total_programmable_blocks` | 74 | name-low | looks like it |   |
| `0x27ed81` | `stock_edid_programmable_len_x2` | 22 | name-low | looks like it |   |
| `0x27ede9` | `stock_edid_eeprom_area_size` | 99 | name-medium | behaviour |   |
| `0x27ee4c` | `stock_edid_block_sum16` | 27 | name-low | looks like it |   |
| `0x27ee7d` | `stock_edid_set_week_year` | 8 | name-low | looks like it |   |
| `0x27eecc` | `stock_edid_block_checksum_write` | 27 | name-low | looks like it |   |
| `0x27eee7` | `stock_edid_already_programmed` | 16 | name-medium | behaviour |   |
| `0x27f6b5` | `stock_edid_slot_bus_release` | 20 | name-low | looks like it |   |
| `0x27f988` | `stock_edid_block_sum_and_checksum_ok` | 165 | name-low | looks like it |   |
| `0x27fa2d` | `stock_edid_slot_serial_patch` | 143 | name-medium | its texts |   |
| `0x280176` | `stock_edid_slots_program_defaults` | 394 | name-medium | behaviour |   |
| `0x28050c` | `stock_edid_block_read` | 159 | name-low | looks like it |   |
| `0x2805ab` | `stock_edid_slot_load_validate` | 451 | name-low | looks like it |   |
| `0x28076e` | `stock_edid_ram_buffers_load_all` | 130 | name-low | looks like it |   |
| `0x2807f0` | `stock_edid_verify_all_slots` | 191 | name-low | looks like it |   |
| `0x2808dc` | `stock_edid_boot_program` | 58 | name-low | looks like it |   |
| `0x2da1f0` | `stock_read_101ef2_with_c83e` | 79 | name-medium | behaviour |   |

## Control messages

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x208049` | `stock_byte_in_list_2e8808` | 37 | name-medium | behaviour |   |
| `0x20c0be` | `stock_dell_cal_subcode_dispatch` | 5,718 | name-low | looks like it |   |
| `0x20f69f` | `stock_ddc_port_reg16_get` | 91 | name-low | looks like it |   |
| `0x20f6fa` | `stock_ddc_port_reg_offset` | 33 | name-medium | behaviour |   |
| `0x20f71b` | `stock_ddc_port_ctrl_set_bit3` | 111 | name-low | looks like it |   |
| `0x20f78a` | `stock_ddc_port_ctrl_set_bits45` | 111 | name-low | looks like it |   |
| `0x20f7f9` | `stock_ddc_port_bit6_get` | 91 | name-low | looks like it |   |
| `0x20f854` | `stock_ddc_port_bit7_get` | 95 | name-low | looks like it |   |
| `0x20f8b3` | `stock_ddc_port_event_bit_get` | 97 | name-low | looks like it |   |
| `0x20f914` | `stock_ddc_port_flags_set` | 111 | name-low | looks like it |   |
| `0x20f983` | `stock_ddc_port_tx_byte_write` | 71 | name-low | looks like it |   |
| `0x20fa39` | `stock_ddc_port_status_get` | 91 | name-low | looks like it |   |
| `0x20fa94` | `stock_ddc_port_data_get` | 91 | name-low | looks like it |   |
| `0x20faef` | `stock_ddc_rx_state_clear` | 70 | name-medium | behaviour |   |
| `0x20fb35` | `stock_ddc_port_flags_clear` | 29 | name-medium | behaviour |   |
| `0x20fb52` | `stock_ddc_reply_checksum_xor` | 55 | name-low | looks like it |   |
| `0x20fb89` | `stock_ddc_slave_port_service` | 2,060 | name-low | looks like it |   |
| `0x210429` | `stock_ddc_wait_state6_clear` | 78 | name-medium | behaviour |   |
| `0x210477` | `stock_ddc_reply_checksum_and_transmit` | 362 | name-low | looks like it |   |
| `0x2105e1` | `stock_ddc_ci_request_complete_handler` | 246 | name-low | looks like it |   |
| `0x210d0a` | `stock_ddc_slave_init` | 992 | name-low | looks like it |   |
| `0x2343f5` | `stock_byte_in_list_2e94b8` | 37 | name-low | looks like it |   |
| `0x23588b` | `stock_port3_uniformity_command` | 397 | name-medium | behaviour |   |
| `0x2412d6` | `stock_window_input_csc_select` | 379 | name-low | looks like it |   |
| `0x26b358` | `stock_vcp_apply_multiwindow_mode` | 237 | name-medium | behaviour |   |
| `0x272667` | `stock_vendor_scaler_reg_read8` | 93 | name-low | looks like it |   |
| `0x2726c4` | `stock_vendor_reg_write` | 171 | name-low | looks like it |   |
| `0x27276f` | `stock_ddc_vendor_backlight_testpattern_cmds` | 1,761 | name-medium | its texts |   |
| `0x272e50` | `stock_ddc_vendor_type_router` | 157 | name-low | looks like it |   |
| `0x272eed` | `stock_ddc_dc_frame_dispatch` | 21,221 | name-medium | its texts |   |
| `0x2781d2` | `stock_ddc_ci_command_dispatch` ‡ | 16,305 | name-medium | its texts |   |
| `0x27ea90` | `stock_factory_get_model_code` | 80 | name-medium | its texts |   |
| `0x27eae0` | `stock_factory_get_model_name` | 68 | name-medium | its texts |   |
| `0x27eb24` | `stock_factory_get_fw_part_string` | 67 | name-medium | its texts |   |
| `0x27eb67` | `stock_factory_get_build_date` | 93 | name-medium | its texts |   |
| `0x27ebc4` | `stock_c0_cc_field_len` | 4 | name-low | looks like it |   |
| `0x27ebc8` | `stock_model_name_strlen` | 58 | name-medium | its texts |   |
| `0x27ec02` | `stock_c0_ee_field_len` | 4 | name-low | looks like it |   |
| `0x27ec06` | `stock_c0_de_field_len` | 4 | name-low | looks like it |   |
| `0x27ec18` | `stock_factory_set_usage_time` | 93 | name-low | looks like it |   |
| `0x27ec75` | `stock_factory_get_usage_time` | 109 | name-medium | behaviour |   |
| `0x27f11a` | `stock_c0_66_service_flag_clear_ff` | 24 | name-low | looks like it |   |
| `0x27f14f` | `stock_edid_programmed_flag_clear` | 24 | name-low | looks like it |   |
| `0x27f203` | `stock_c0_88_eeprom_write_0xced` | 14 | name-low | looks like it |   |
| `0x27fb66` | `stock_edid_checksums_read` | 70 | name-medium | behaviour |   |
| `0x2813ec` | `stock_ddc_vendor_c6_c8_getset` | 5,309 | name-medium | behaviour |   |
| `0x2828a9` | `stock_ddc_vendor_c0_command_handler` | 2,337 | name-medium | behaviour |   |
| `0x2b2ef3` | `stock_window_csc_matrix_select` | 353 | name-low | looks like it |   |
