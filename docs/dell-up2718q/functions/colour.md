# Functions: colour, hdr and calibration

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Colour and HDR

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x208441` | `stock_final_table_channels_load` | 70 | name-low | looks like it |   |
| `0x208487` | `stock_matrix_record_load_by_id` | 162 | name-low | looks like it |   |
| `0x208529` | `stock_window_colour_luts_enable_set` | 86 | name-none | not recorded |   |
| `0x20857f` | `stock_colour_space_cal_load` | 507 | name-low | looks like it |   |
| `0x20877a` | `stock_hdr_normal_load` | 93 | read-medium | see the header | `void (void)` |
| `0x208f2d` | `stock_input_rgb_to_ycc_coef_get` | 182 | name-low | looks like it |   |
| `0x208fe3` | `stock_dlc_luma_curve_write` | 203 | name-low | looks like it |   |
| `0x2092a1` | `stock_color_hue_enable` | 171 | name-low | looks like it |   |
| `0x20934c` | `stock_color_axis_third_set` | 151 | name-low | looks like it |   |
| `0x2093e3` | `stock_color_third_value_enable` | 183 | name-low | looks like it |   |
| `0x20949a` | `stock_window_input_range_stage_set` | 203 | name-low | looks like it |   |
| `0x2096a9` | `stock_dlc_histogram_arm` | 173 | name-low | looks like it |   |
| `0x209756` | `stock_window_yuv_path_blocks_set` | 447 | name-medium | behaviour |   |
| `0x209915` | `stock_rgb_offset_enable` | 162 | name-low | looks like it |   |
| `0x209ab5` | `stock_color_saturation_enable` | 270 | name-low | looks like it |   |
| `0x209cd2` | `stock_degamma_sram_channel_write_256` | 303 | name-medium | behaviour |   |
| `0x209f8b` | `stock_window_gamma_lut_enable_hw` | 190 | name-low | looks like it |   |
| `0x20a049` | `stock_window_degamma_lut_enable_hw` | 190 | name-low | looks like it |   |
| `0x20a107` | `stock_window_tables_enable` | 251 | name-low | looks like it |   |
| `0x20a202` | `stock_post_lut_enable` | 167 | name-low | looks like it |   |
| `0x20a2a9` | `stock_color_saturation_set` | 315 | name-medium | behaviour |   |
| `0x20a3e4` | `stock_write_gamma_lut_12bit` | 297 | name-medium | behaviour |   |
| `0x20a50d` | `stock_write_gamma_lut_preset` | 294 | name-low | looks like it |   |
| `0x20a633` | `stock_window_degamma_load_channel_raw` | 299 | name-low | looks like it |   |
| `0x20a75e` | `stock_luma_histogram_read` | 611 | name-medium | behaviour |   |
| `0x20aa43` | `stock_input_csc_program` | 590 | name-low | looks like it |   |
| `0x20ac91` | `stock_write_post_lut` | 276 | name-low | looks like it |   |
| `0x20ae56` | `stock_window_table10_load_channel` | 457 | name-low | looks like it |   |
| `0x2205a2` | `stock_pipe_reg_1c_read_14bit` ‡ | 62 | name-low | looks like it |   |
| `0x2351eb` | `stock_uniformity_comp_enable_set` | 31 | name-low | looks like it |   |
| `0x23e1f3` | `stock_uniformity_comp_select` | 583 | name-medium | behaviour |   |
| `0x23e43a` | `stock_uniformity_comp_apply` | 48 | name-medium | behaviour |   |
| `0x23e575` | `stock_window_gamma_lut_enable` | 45 | name-medium | behaviour |   |
| `0x23e6c6` | `stock_window_degamma_lut_enable` | 45 | name-medium | behaviour |   |
| `0x23e733` | `stock_window_apply_yuv_path_blocks` | 55 | tested | see the header | `uint32_t (uint32_t win)` |
| `0x23e772` | `stock_window_apply_input_csc_range` | 106 | name-medium | behaviour |   |
| `0x23e803` | `stock_window_set_custom_rgb_offset` | 84 | name-medium | behaviour |   |
| `0x23e8ab` | `stock_window_degamma_load_raw` | 59 | name-medium | behaviour |   |
| `0x23e8e6` | `stock_window_degamma_load_12bit` | 59 | name-medium | behaviour |   |
| `0x23eb2c` | `stock_apply_mode_brightness` | 344 | name-medium | behaviour |   |
| `0x243006` | `stock_window_set_capture_chroma_bits` | 201 | name-low | looks like it |   |
| `0x24351e` | `stock_window_source_colour_format_get` | 72 | name-low | looks like it |   |
| `0x249dd6` | `stock_dlc_curve_slew` | 216 | name-medium | behaviour |   |
| `0x249eae` | `stock_dlc_update` | 36 | name-medium | behaviour |   |
| `0x249ed2` | `stock_dlc_main_loop_step` | 63 | name-medium | behaviour |   |
| `0x261a04` | `stock_hdmi_avi_content_type_get` | 159 | name-low | looks like it |   |
| `0x262b39` | `stock_window_reapply_picture` | 478 | name-medium | behaviour |   |
| `0x26323c` | `stock_window_picture_setup_apply` | 238 | name-medium | looks like it |   |
| `0x2641f6` | `stock_saturation_rescale_to_0_100` | 135 | name-low | looks like it |   |
| `0x266b04` | `stock_offset_add_clamp_u16` | 58 | tested | see the header | `uint32_t (uint32_t mode, uint32_t v, uint32_t lo, uint32_t hi, uint32_t off)` |
| `0x267670` | `stock_hue_osd_to_angle_deg` | 56 | tested | see the header | `uint16_t (uint8_t v)` |
| `0x2676fc` | `stock_osd_mode_group_flag` | 30 | name-medium | behaviour |   |
| `0x267b99` | `stock_is_preset_colorspace_index3` | 115 | name-low | looks like it |   |
| `0x267c16` | `stock_uniformity_flag_for_preset` | 504 | name-medium | behaviour |   |
| `0x2686b6` | `stock_clamp_100_else_15` | 8 | name-low | looks like it |   |
| `0x268b3f` | `stock_osd_custom_offset_g_step` | 507 | name-medium | behaviour |   |
| `0x26dfa7` | `stock_preset_uses_yuv_colour_controls` | 241 | name-low | looks like it |   |
| `0x26e098` | `stock_osd_custom_gain_r_step` | 479 | name-medium | behaviour |   |
| `0x26e277` | `stock_osd_custom_gain_g_step` | 479 | name-medium | behaviour |   |
| `0x26e456` | `stock_osd_custom_gain_b_step` | 479 | name-medium | behaviour |   |
| `0x26e635` | `stock_preset_1d_table_load` | 309 | name-medium | behaviour |   |
| `0x26e76a` | `stock_preset_six_axis_load` | 155 | name-medium | behaviour |   |
| `0x26e805` | `stock_preset_apply` | 4,283 | name-low | looks like it |   |
| `0x26fb8f` | `stock_preset_apply_all_windows` | 123 | name-low | looks like it |   |
| `0x271176` | `stock_osd_saturation_step` | 691 | name-medium | behaviour |   |
| `0x271429` | `stock_osd_hue_step` | 676 | name-medium | behaviour |   |
| `0x2722e6` | `stock_copy_preset_gain_to_custom` | 742 | name-medium | behaviour |   |
| `0x27261c` | `stock_preset_reapply_all_unless_smart_hdr` | 75 | name-medium | behaviour |   |
| `0x280dc0` | `stock_reapply_preset_unless_hdr` | 68 | name-medium | behaviour |   |
| `0x2b2e7d` | `stock_colour_record_bit0_set` | 59 | name-low | looks like it |   |
| `0x2b2eb8` | `stock_any_colour_offset_nonzero` | 59 | name-medium | behaviour |   |
| `0x2b3054` | `stock_colour_set_matrix_3c` | 21 | tested | see the header | `uint32_t (uint32_t w, uint32_t m)` |
| `0x2b311d` | `stock_colour_set_matrix_34` | 21 | tested | see the header | `uint32_t (uint32_t w, uint32_t m)` |
| `0x2b3192` | `stock_reset_ace_controls_to_neutral` | 160 | name-medium | behaviour |   |
| `0x2b3232` | `stock_load_gamut_matrix_3x3` | 257 | name-medium | behaviour |   |
| `0x2b3333` | `stock_program_colour_matrix_3x3` | 255 | name-medium | behaviour |   |
| `0x2b3432` | `stock_reset_window_gain_stage` | 242 | name-medium | behaviour |   |
| `0x2b3524` | `stock_set_gamut_matrix_enable` | 153 | name-medium | behaviour |   |
| `0x2b363f` | `stock_colour_set_matrix_38` | 23 | name-medium | behaviour |   |
| `0x2b3656` | `stock_window_set_linear_gain_stage_enable` | 144 | name-low | looks like it |   |
| `0x2b36e6` | `stock_write_window_gains_linear_stage` | 242 | name-medium | behaviour |   |
| `0x2b37d8` | `stock_hdr_matrix_clamp_bit_set` | 138 | name-medium | behaviour |   |
| `0x2b394a` | `stock_window_output_gain_stage_enable_set` | 141 | name-low | looks like it |   |
| `0x2b39d7` | `stock_write_window_gains_output_stage` | 236 | name-medium | behaviour |   |
| `0x2b3ac3` | `stock_write_window_gains` | 30 | name-medium | behaviour |   |
| `0x2b3ae1` | `stock_set_colour_matrix_control` | 157 | name-low | looks like it |   |
| `0x2b3b7e` | `stock_compose_program_matrix_rgb` | 467 | name-medium | behaviour |   |
| `0x2b3d95` | `stock_set_window_master_gain` | 56 | name-medium | behaviour |   |
| `0x2b3dcd` | `stock_compose_program_matrix_hue_sat` | 330 | name-medium | behaviour |   |
| `0x2b3f17` | `stock_set_window_rgb_gains_yuv` | 68 | name-medium | behaviour |   |
| `0x2b3f5b` | `stock_colour_records_init` | 252 | name-medium | behaviour |   |
| `0x2b4057` | `stock_set_window_master_gain_yuv` | 56 | name-medium | behaviour |   |
| `0x2b411d` | `stock_build_hue_sat_matrix` | 141 | name-low | looks like it |   |
| `0x2b41aa` | `stock_ace_set_hue` | 47 | name-low | looks like it |   |
| `0x2b41d9` | `stock_ace_set_saturation` | 47 | name-low | looks like it |   |
| `0x2b4208` | `stock_ace_set_all` | 89 | name-low | looks like it |   |
| `0x2b4261` | `stock_classify_primary_by_xy` | 142 | tested | see the header | `int (float x, float y)` |
| `0x2b42ef` | `stock_primaries_all_nonzero` | 229 | tested | see the header | `unsigned char (const float *p)` |
| `0x2b43d4` | `stock_primaries_clear` | 29 | name-low | looks like it |   |
| `0x2b43f1` | `stock_hdr_peak_black_param_build` | 352 | name-low | looks like it |   |
| `0x2b45b5` | `stock_set_luminance_from_ten_thousandths` | 44 | tested | see the header | `void (int v)` |
| `0x2b45e1` | `stock_primaries_to_xyz2rgb_matrix` | 709 | name-low | looks like it |   |
| `0x2b48a6` | `stock_mat3x3_invert_float` | 529 | name-low | looks like it |   |
| `0x2b4ab7` | `stock_mat3x3_mul_float` | 249 | tested | see the header | `float * (float *out, const float *a, const float *b)` |
| `0x2b4bb0` | `stock_hdr_metadata_changed` | 108 | name-low | looks like it |   |
| `0x2b4c1c` | `stock_hdr_override_block_copy` | 45 | name-medium | behaviour |   |
| `0x2b4cad` | `stock_hdr_metadata_sanitise` | 111 | name-low | looks like it |   |
| `0x2b4d1c` | `stock_set_flag_473675` | 14 | tested | see the header | `uint32_t (void)` |
| `0x2b4d2a` | `stock_window_source_type` | 61 | name-medium | behaviour |   |
| `0x2b4d67` | `stock_hdr_active_get` | 10 | name-medium | behaviour |   |
| `0x2b4d71` | `stock_smart_hdr_picture_controls_set` | 197 | name-low | looks like it |   |
| `0x2b4e36` | `stock_hdr_set_display_params` | 351 | name-medium | behaviour |   |
| `0x2b4f95` | `stock_hdr_override_clear` | 83 | name-medium | behaviour |   |
| `0x2b4fe8` | `stock_hdr_constants_load_with_overrides` | 371 | name-medium | behaviour |   |
| `0x2b5175` | `stock_hdr_infoframe_read_and_parse` | 649 | name-medium | behaviour |   |
| `0x2b53fe` | `stock_hdr_get_window_metadata` | 45 | name-medium | behaviour |   |
| `0x2b542b` | `stock_hdr_metadata_get_sanitised` | 86 | name-low | looks like it |   |
| `0x2b54ed` | `stock_hdr_gamut_matrix_build_apply` | 661 | name-medium | behaviour |   |
| `0x2b5782` | `stock_hdr_source_primaries_select` | 977 | name-low | looks like it |   |
| `0x2b5bc7` | `stock_hdr_mode_apply` | 1,694 | name-low | looks like it |   |
| `0x2b6265` | `stock_hdr_mode_event_handler` | 889 | name-low | looks like it |   |
| `0x2b65de` | `stock_pow_u16_q12` | 223 | name-medium | behaviour |   |
| `0x2b66bd` | `stock_pow_code_q12` | 56 | name-medium | behaviour |   |
| `0x2b6798` | `stock_pow_u16_q12_wide_b` | 251 | name-low | looks like it |   |
| `0x2b6893` | `stock_pow_q16_1to2` | 132 | tested | see the header | `uint32_t (uint32_t x, uint32_t p)` |
| `0x2b6917` | `stock_pow_q16_0to2` | 42 | name-medium | behaviour |   |
| `0x2b6941` | `stock_oetf_power_linear_q16` | 160 | tested | see the header | `uint32_t (uint32_t x, uint32_t g, uint32_t c, uint32_t knee, uint32_t slope, uint32_t f, uint8_t flag)` |
| `0x2b6cf5` | `stock_tone_curve_pq_to_gamma22` | 367 | name-medium | behaviour |   |
| `0x2b6e64` | `stock_tone_curve_generate_knee_power` | 1,238 | name-low | looks like it |   |
| `0x2b733a` | `stock_pq_st2084_lut513_build` | 470 | name-medium | behaviour |   |
| `0x2b7568` | `stock_pack_minifloat_e5m14` | 33 | tested | see the header | `uint32_t (uint32_t x)` |
| `0x2b7589` | `stock_matrix3x3_to_s1_14` | 192 | tested | see the header | `int (const float *m, short *out)` |
| `0x2b7721` | `stock_window_set_gamma_autodownload` | 105 | name-low | looks like it |   |
| `0x2b778a` | `stock_set_hdr_block_frame_size` | 152 | name-low | looks like it |   |
| `0x2b7832` | `stock_window_scaler_bk7b_reg6e_write` | 75 | name-low | looks like it |   |
| `0x2b787d` | `stock_gamut_matrix_3x3_write_bk7b` | 112 | name-low | looks like it |   |
| `0x2b78ed` | `stock_gamut_matrix_load_identity` | 163 | name-medium | behaviour |   |
| `0x2b7990` | `stock_hdr_gamut_matrix_quantise_apply` | 374 | name-medium | behaviour |   |
| `0x2b7b06` | `stock_lut_segment_config_7c80` | 865 | name-low | looks like it |   |
| `0x2b7e78` | `stock_program_xc_7a_80_96` | 202 | name-medium | behaviour |   |
| `0x2b7f56` | `stock_lut_node_table_7c80_init` | 1,685 | name-low | looks like it |   |
| `0x2b85eb` | `stock_hdr_ycc_to_rgb_coefficients_load` | 345 | name-low | looks like it |   |
| `0x2b8744` | `stock_hdr_bank_registers_configure` | 341 | name-low | looks like it |   |
| `0x2b8899` | `stock_lut_upload_nodes` | 942 | name-medium | behaviour |   |
| `0x2b8c47` | `stock_tone_lut2_load_enable` | 178 | name-medium | behaviour |   |
| `0x2b8dcd` | `stock_xc_lut_bank_7a90_identity_load` | 308 | name-medium | behaviour |   |
| `0x2b8f01` | `stock_reset_xc_7a_lut_stage` | 258 | name-medium | behaviour |   |
| `0x2b9003` | `stock_csc_rgb2ycc_matrix_load` | 777 | name-low | looks like it |   |
| `0x2b930c` | `stock_ycc_to_rgb_matrix_load_by_colorimetry` | 725 | name-medium | behaviour |   |
| `0x2b95e1` | `stock_hdr_matrix3x3_registers_load` | 498 | name-medium | behaviour |   |
| `0x2b9841` | `stock_hdr_csc_stage_load_dispatch` | 35 | name-low | looks like it |   |
| `0x2b9864` | `stock_window_setup_autodownload_67` | 180 | name-medium | behaviour |   |
| `0x2b9918` | `stock_hdr_ycc_coef_wrapper` | 113 | name-medium | behaviour |   |
| `0x2b9989` | `stock_hdr_metadata_store_chromaticity` | 72 | name-medium | behaviour |   |
| `0x2b99d1` | `stock_cfd_send_cmd_0f` | 94 | name-medium | behaviour |   |
| `0x2b9a2f` | `stock_cfd_send_cmd_0c` | 83 | name-medium | behaviour |   |
| `0x2b9a82` | `stock_cfd_send_cmd_11` | 83 | name-medium | behaviour |   |
| `0x2b9ad5` | `stock_cfd_send_panel_info` | 381 | name-medium | behaviour |   |
| `0x2b9c52` | `stock_cfd_send_cmd_14` | 121 | name-medium | behaviour |   |
| `0x2b9d10` | `stock_cfd_set_input_format` | 364 | name-medium | behaviour |   |
| `0x2ba0a7` | `stock_cfd_wait_wrapper` | 18 | name-medium | behaviour |   |
| `0x2ba0d7` | `stock_program_xc_4e_window` | 240 | name-low | looks like it |   |
| `0x2ba226` | `stock_get_window_source_format` | 114 | name-medium | behaviour |   |
| `0x2ba342` | `stock_csc_matrix_save` | 44 | name-medium | behaviour |   |
| `0x2ba36e` | `stock_mat3_mul_q10` | 84 | name-low | looks like it |   |
| `0x2ba3c2` | `stock_picture_matrix_compose` | 327 | name-low | looks like it |   |
| `0x2ba509` | `stock_color_format_decode` | 367 | name-low | looks like it |   |
| `0x2ba678` | `stock_matrix3x3_invert_q50000` | 911 | name-low | looks like it |   |
| `0x2baa07` | `stock_cfd_csc_matrix_build` | 1,182 | name-low | looks like it |   |
| `0x2baea5` | `stock_tc_descriptor_fill` | 572 | name-low | looks like it |   |
| `0x2bb165` | `stock_pow_u16_q12_wide` | 251 | name-medium | behaviour |   |
| `0x2bb260` | `stock_fixed_pow` | 711 | name-medium | behaviour |   |
| `0x2bb527` | `stock_pow_q29_0to2` | 66 | name-medium | behaviour |   |
| `0x2bb569` | `stock_pq_eotf_u16` | 163 | name-low | looks like it |   |
| `0x2bb60c` | `stock_eotf_power_linear_q16` | 132 | name-medium | behaviour |   |
| `0x2bb690` | `stock_bt1886_inverse_eotf` | 160 | name-low | looks like it |   |
| `0x2bb730` | `stock_colour_primaries_from_h273` | 402 | name-low | looks like it |   |
| `0x2bb8c2` | `stock_gamut_desc_fill` | 171 | name-medium | behaviour |   |
| `0x2bba9e` | `stock_primaries_to_xyz_matrix` | 633 | name-medium | behaviour |   |
| `0x2bbd17` | `stock_gamut_matrix_compose` | 831 | name-low | looks like it |   |
| `0x2bc056` | `stock_gamut_matrix_green_remix` | 551 | name-low | looks like it |   |
| `0x2bc27d` | `stock_gamut_matrix_from_primaries` | 213 | name-medium | behaviour |   |
| `0x2bc352` | `stock_eotf_power_linear_scaled` | 205 | name-low | looks like it |   |
| `0x2bc41f` | `stock_cfd_transfer_curve_generate` | 1,303 | name-low | looks like it |   |
| `0x2bc936` | `stock_oetf_power_linear` | 141 | name-medium | behaviour |   |
| `0x2bc9c3` | `stock_cfd_transfer_curve_build` | 724 | name-low | looks like it |   |
| `0x2bcc97` | `stock_pq_inverse_eotf_q26` | 148 | name-low | looks like it |   |
| `0x2bcd2b` | `stock_sdr_to_pq_slope_table` | 263 | name-medium | behaviour |   |
| `0x2bce32` | `stock_cfd_write_135c02_0f` | 12 | name-low | looks like it |   |
| `0x2bce3e` | `stock_pq_ratio_line_fit_prepare` | 635 | name-medium | behaviour |   |
| `0x2bd0b9` | `stock_reg_write_xc7b_3f` | 171 | name-medium | behaviour |   |
| `0x2bd19b` | `stock_sc_bk25_sub_color_matrix_write` | 706 | name-low | looks like it |   |
| `0x2bd45d` | `stock_write_color_matrix_bk25` | 1,379 | name-low | looks like it |   |
| `0x2bd9c0` | `stock_sc_bk0f_color_matrix_write` | 724 | name-low | looks like it |   |
| `0x2bdc94` | `stock_sc_bk10_output_matrix_write` | 841 | name-low | looks like it |   |
| `0x2bdfdd` | `stock_bk7a_window_block_d_set` | 380 | name-low | looks like it |   |
| `0x2be197` | `stock_cfd_xc7a_reg02_bit5_enable` | 185 | name-low | looks like it |   |
| `0x2be26d` | `stock_xc7a_reg58_bit4_set` | 216 | name-low | looks like it |   |
| `0x2be37c` | `stock_bk7a_window_block_b_set` | 658 | name-low | looks like it |   |
| `0x2be689` | `stock_bk7a_window_block_c_set` | 462 | name-low | looks like it |   |
| `0x2be8ce` | `stock_bk7a_curve32_load` | 970 | name-low | looks like it |   |
| `0x2bec98` | `stock_curve32_preset_apply` | 435 | name-low | looks like it |   |
| `0x2bee4b` | `stock_cfd_xc7a_reg01_bit0_enable` | 181 | name-low | looks like it |   |
| `0x2bef1d` | `stock_xc_bk5c_reg01_bit4_set` | 136 | name-low | looks like it |   |
| `0x2befc0` | `stock_write_color_matrix_bk7b` | 1,582 | name-low | looks like it |   |
| `0x2bf5ee` | `stock_gamut_matrix_apply` | 183 | name-medium | behaviour |   |
| `0x2bf6a5` | `stock_cfd_lut_regs_program_f` | 2,839 | name-low | callers |   |
| `0x2c01bc` | `stock_cfd_lut_regs_program_e` | 3,414 | name-low | callers |   |
| `0x2c0f12` | `stock_cfd_lut_regs_program_block_b` | 6,050 | name-low | looks like it |   |
| `0x2c26b4` | `stock_cfd_lut_regs_program_block_a` | 8,714 | name-low | looks like it |   |
| `0x2c48be` | `stock_lut1d_512x12_download_bk7a` | 1,121 | name-low | looks like it |   |
| `0x2c5f7c` | `stock_xc_stage7a_setup_and_3dlut` | 1,357 | name-medium | behaviour |   |
| `0x2c6a53` | `stock_bk7a_window_block_a_set` | 680 | name-low | looks like it |   |
| `0x2c6d3e` | `stock_sc_bk18_bk1a_bk1b_limits_open` | 1,110 | name-low | looks like it |   |
| `0x2c7194` | `stock_sc_bk1b_clip_limits_set` | 1,259 | name-low | looks like it |   |
| `0x2c78da` | `stock_cfd_gamma_lut_enable_set` | 260 | name-low | looks like it |   |
| `0x2c79de` | `stock_cfd_bk25_bit1_enable_set` | 277 | name-low | looks like it |   |
| `0x2c7af3` | `stock_sc_bk25_linear_rgb_clip_presets` | 1,502 | name-medium | behaviour |   |
| `0x2c81f2` | `stock_sc_bk25_linear_rgb_comp_presets` | 1,475 | name-low | looks like it |   |
| `0x2c88d6` | `stock_cfd_degamma_lut_enable_set` | 260 | name-low | looks like it |   |
| `0x2c89da` | `stock_sc_bk0f_window_block_limits_set` | 1,958 | name-low | looks like it |   |
| `0x2c9180` | `stock_sc_bk25_lut_download_257` | 369 | name-low | looks like it |   |
| `0x2c92f1` | `stock_cfd_lut_download_dispatch` | 62 | name-medium | behaviour |   |
| `0x2c932f` | `stock_cfd_load_transfer_curve` | 291 | name-medium | behaviour |   |
| `0x2c9452` | `stock_cfd_lut_regs_program_window_d` | 3,130 | name-low | callers |   |
| `0x2ca08c` | `stock_cfd_lut_regs_program_c` | 1,609 | name-low | callers |   |
| `0x2cae2e` | `stock_window_degamma_load_table_u32` | 284 | name-low | looks like it |   |
| `0x2caf4a` | `stock_hdr_block_bk79_bk7a_setup` | 1,562 | name-low | looks like it |   |
| `0x2cb581` | `stock_load_degamma_sram_bk2d` | 1,609 | name-low | looks like it |   |
| `0x2cbc2b` | `stock_cfd_transfer_curve_build_from_table` | 322 | name-medium | behaviour |   |
| `0x2cbe9f` | `stock_cfd_csc_apply` | 250 | name-low | looks like it |   |
| `0x2cc35b` | `stock_csc_matrix_stage_dispatch` | 117 | name-medium | behaviour |   |
| `0x2cc3d0` | `stock_picture_adjust_matrix_build` | 421 | name-medium | behaviour |   |
| `0x2cc575` | `stock_picture_adjust_apply` | 81 | name-medium | behaviour |   |
| `0x2cc609` | `stock_curve_segment_interpolate` | 83 | name-low | looks like it |   |
| `0x2cc65c` | `stock_tone_curve_knee_points` | 236 | name-low | looks like it |   |
| `0x2cc804` | `stock_histogram_split_means` | 244 | name-low | looks like it |   |
| `0x2cc8f8` | `stock_histogram_smooth_121` | 69 | name-low | looks like it |   |
| `0x2cc93d` | `stock_curve_upsample_32_to_256` | 192 | name-low | looks like it |   |
| `0x2cc9fd` | `stock_histogram_cdf_inverse_lookup` | 80 | name-low | looks like it |   |
| `0x2cca81` | `stock_contrast_slope_weights` | 233 | name-medium | behaviour |   |
| `0x2ccb88` | `stock_curve_expand_256_to_512_12bit` | 138 | name-medium | behaviour |   |
| `0x2ccc12` | `stock_curve_sample_18_points` | 120 | tested | see the header | `void (const uint16_t *in, int *out)` |
| `0x2ccc8a` | `stock_cumulative_sum_256` | 35 | name-low | looks like it |   |
| `0x2cccad` | `stock_curve_rescale_256` | 36 | tested | see the header | `void (uint32_t *a, uint32_t hi, uint32_t lo, uint32_t div)` |
| `0x2cccd1` | `stock_curve_stretch_ends` | 126 | name-medium | behaviour |   |
| `0x2ccd4f` | `stock_dlc_histogram_temporal_filter` | 398 | name-medium | behaviour |   |
| `0x2ccedd` | `stock_dlc_curve_temporal_filter` | 391 | name-medium | behaviour |   |
| `0x2cd064` | `stock_nits_to_pq10` | 218 | name-medium | behaviour |   |
| `0x2cd13e` | `stock_hdr_histogram_prepare_and_luma_stats` | 645 | name-medium | behaviour |   |
| `0x2cd3c3` | `stock_tonemap_lut_set_low_bits` | 546 | name-medium | behaviour |   |
| `0x2cd5e5` | `stock_tonemap_lut18_write_10bit` | 263 | name-low | looks like it |   |
| `0x2cd6ec` | `stock_tonemap_lut18_write_table` | 325 | name-medium | behaviour |   |
| `0x2cd831` | `stock_oetf_gamma22_14bit` | 67 | name-medium | behaviour |   |
| `0x2cd874` | `stock_dlc_tone_curve_build` | 565 | name-medium | behaviour |   |
| `0x2cdaa9` | `stock_tonemap_curve_remap_to_peak` | 285 | name-low | looks like it |   |
| `0x2cdbc6` | `stock_tonemap_mode1_dlc_curve` | 472 | name-medium | behaviour |   |
| `0x2cdd9e` | `stock_tonemap_control_points_build` | 568 | name-low | looks like it |   |
| `0x2ce001` | `stock_tonemap_mode2_curve_build` | 434 | name-low | looks like it |   |
| `0x2ce1b3` | `stock_tonemap_mode3_clipped_ramp_build` | 214 | name-low | looks like it |   |
| `0x2ce28d` | `stock_tonemap_reg_override_set` | 221 | name-low | looks like it |   |
| `0x2ce36e` | `stock_tonemap_param_sync` | 824 | name-medium | behaviour |   |
| `0x2ce6a6` | `stock_tonemap_points_register_update` | 508 | name-medium | behaviour |   |
| `0x2ce8a2` | `stock_tonemap_mode0_spline` | 1,604 | name-medium | behaviour |   |
| `0x2cf02f` | `stock_cfd_colour_format_code` | 123 | name-low | looks like it |   |
| `0x2cf0aa` | `stock_cfd_data_format_clamp` | 20 | name-low | looks like it |   |
| `0x2cf196` | `stock_cfd_set_path_select` | 107 | name-low | looks like it |   |
| `0x2cf247` | `stock_cfd_window_size_write` | 198 | name-low | looks like it |   |
| `0x2cf34d` | `stock_cfd_set_79_0e_bits67` | 102 | name-low | looks like it |   |
| `0x2cf926` | `stock_autodownload_trigger` | 413 | name-low | looks like it |   |
| `0x2cfac3` | `stock_autodownload_configure` | 537 | name-low | looks like it |   |
| `0x2cfcdc` | `stock_cfd_hw_init` | 380 | name-low | looks like it |   |
| `0x2d007c` | `stock_cfd_set_tone_map_params` | 80 | name-medium | behaviour |   |
| `0x2d00cc` | `stock_cfd_set_sdr_ip_params` | 241 | name-medium | behaviour |   |
| `0x2d01bd` | `stock_cfd_set_hdr_ip_params` | 84 | name-medium | behaviour |   |
| `0x2d0211` | `stock_cfd_set_main_control` | 574 | name-medium | behaviour |   |
| `0x2d05a5` | `stock_cfd_set_output_picture_params` | 203 | name-medium | behaviour |   |
| `0x2d0745` | `stock_cfd_set_output_format_params` | 141 | name-low | looks like it |   |
| `0x2d07d2` | `stock_cfd_ioctl_xc_cfd_control` | 5,278 | name-low | looks like it |   |
| `0x2d1d90` | `stock_picture_record_clamp_bytes6_7` | 40 | name-low | looks like it |   |
| `0x2d1db8` | `stock_cfd_clamp_block_modes` | 67 | name-low | looks like it |   |
| `0x2d1dfb` | `stock_picture_record_validate_a` | 816 | name-low | looks like it |   |
| `0x2d212b` | `stock_picture_record_validate_b` | 779 | name-medium | behaviour |   |
| `0x2d2436` | `stock_cfd_pipeline_resolve_byte4b` | 89 | name-low | looks like it |   |
| `0x2d248f` | `stock_cfd_pipeline_resolve_byte4a` | 93 | name-low | looks like it |   |
| `0x2d24ec` | `stock_cfd_pipeline_resolve_byte0b` | 101 | name-low | looks like it |   |
| `0x2d2551` | `stock_picture_record_resolve_byte07_format_out` | 147 | name-low | looks like it |   |
| `0x2d25e4` | `stock_cfd_resolve_field_13_pipeline_case` | 339 | name-low | looks like it |   |
| `0x2d2737` | `stock_picture_record_resolve_byte06_out` | 149 | name-low | looks like it |   |
| `0x2d27cc` | `stock_cfd_resolve_field_3a` | 41 | name-medium | behaviour |   |
| `0x2d27fd` | `stock_cfd_block_resolve_byte46` | 88 | name-low | looks like it |   |
| `0x2d2855` | `stock_cfd_resolve_field_36` | 78 | name-low | looks like it |   |
| `0x2d28a3` | `stock_cfd_resolve_field_12` | 78 | name-low | looks like it |   |
| `0x2d28f1` | `stock_cfd_resolve_field_11` | 78 | name-low | looks like it |   |
| `0x2d298d` | `stock_cfd_resolve_field_0e` | 78 | name-low | looks like it |   |
| `0x2d29db` | `stock_cfd_resolve_field_0f` | 78 | name-low | looks like it |   |
| `0x2d2a29` | `stock_cfd_resolve_field_0d` | 78 | name-low | looks like it |   |
| `0x2d2a77` | `stock_cfd_resolve_field_0c` | 78 | name-low | looks like it |   |
| `0x2d2ac5` | `stock_cfd_pipeline_resolve_byte07` | 96 | name-low | looks like it |   |
| `0x2d2bc1` | `stock_cfd_pipeline_resolve_byte3c` | 102 | name-low | looks like it |   |
| `0x2d2c27` | `stock_cfd_pipeline_resolve_byte39` | 102 | name-low | looks like it |   |
| `0x2d2d41` | `stock_cfd_pipeline_resolve_byte30` | 116 | name-low | looks like it |   |
| `0x2d2db5` | `stock_cfd_pipeline_resolve_byte2f` | 102 | name-low | looks like it |   |
| `0x2d2e1b` | `stock_cfd_pipeline_resolve_byte1b` | 102 | name-low | looks like it |   |
| `0x2d2e81` | `stock_cfd_pipeline_resolve_byte1a` | 102 | name-low | looks like it |   |
| `0x2d2ee7` | `stock_cfd_pipeline_resolve_byte19` | 102 | name-low | looks like it |   |
| `0x2d2f4d` | `stock_cfd_pipeline_resolve_byte18` | 108 | name-low | looks like it |   |
| `0x2d3007` | `stock_cfd_window_pipeline_apply` | 834 | name-low | looks like it |   |
| `0x2d3349` | `stock_picture_record_resolve_auto` | 714 | name-medium | behaviour |   |
| `0x2d3613` | `stock_picture_record_resolve_bytes6_7_and_latch` | 277 | name-medium | behaviour |   |
| `0x2d3728` | `stock_cfd_block_resolve_byte4a` | 109 | name-low | looks like it |   |
| `0x2d3795` | `stock_cfd_block_resolve_byte49` | 109 | name-low | looks like it |   |
| `0x2d3802` | `stock_cfd_block_resolve_byte48` | 109 | name-low | looks like it |   |
| `0x2d386f` | `stock_cfd_block_resolve_byte47` | 114 | name-low | looks like it |   |
| `0x2d38e1` | `stock_picture_record_resolve_byte45` | 174 | name-low | looks like it |   |
| `0x2d398f` | `stock_cfd_block_resolve_byte44` | 109 | name-low | looks like it |   |
| `0x2d39fc` | `stock_cfd_block_resolve_byte43` | 105 | name-low | looks like it |   |
| `0x2d3a65` | `stock_cfd_block_resolve_byte42` | 111 | name-low | looks like it |   |
| `0x2d3ad4` | `stock_cfd_block_resolve_byte41` | 124 | name-low | looks like it |   |
| `0x2d3b50` | `stock_picture_record_resolve_byte40` | 138 | name-low | looks like it |   |
| `0x2d3bda` | `stock_cfd_block_resolve_byte3f` | 124 | name-low | looks like it |   |
| `0x2d3c56` | `stock_picture_record_resolve_byte3e` | 138 | name-low | looks like it |   |
| `0x2d3ce0` | `stock_cfd_block_resolve_byte39` | 109 | name-low | looks like it |   |
| `0x2d3e31` | `stock_picture_record_resolve_byte27` | 159 | name-low | looks like it |   |
| `0x2d3ed0` | `stock_cfd_block_resolve_byte21` | 134 | name-low | looks like it |   |
| `0x2d3f56` | `stock_picture_record_resolve_byte0d_pic` | 159 | name-low | looks like it |   |
| `0x2d3ff5` | `stock_cfd_resolve_field_09_pipeline_case` | 238 | name-low | looks like it |   |
| `0x2d40e3` | `stock_picture_record_resolve_byte8` | 173 | name-low | looks like it |   |
| `0x2d41f9` | `stock_cfd_picture_record_apply` | 1,427 | name-low | looks like it |   |
| `0x2d478c` | `stock_picture_record_resolve_byte06_pic` | 173 | name-low | looks like it |   |
| `0x2d4839` | `stock_cfd_block_record_build` | 654 | name-medium | behaviour |   |
| `0x2d4ac7` | `stock_cfd_block_resolve_bytec` | 126 | name-low | looks like it |   |
| `0x2d4b45` | `stock_output_record_resolve_byte0d` | 140 | name-low | looks like it |   |
| `0x2d4bd1` | `stock_cfd_block_resolve_byteb` | 129 | name-low | looks like it |   |
| `0x2d4c52` | `stock_cfd_block_resolve_bytea` | 138 | name-low | looks like it |   |
| `0x2d4cdc` | `stock_cfd_apply_block_record` | 452 | name-medium | behaviour |   |
| `0x2d4eb0` | `stock_cfd_transfer_override_for_hdr` | 22 | name-low | looks like it |   |
| `0x2d4ec6` | `stock_cfd_pick_best_format` | 208 | name-low | looks like it |   |
| `0x2d4f96` | `stock_cfd_rgb_format_to_yuv` | 51 | name-low | looks like it |   |
| `0x2d4fc9` | `stock_cfd_check_output_change` | 101 | name-medium | behaviour |   |
| `0x2d502e` | `stock_cfd_reconcile_output_settings` | 222 | name-medium | behaviour |   |
| `0x2d510c` | `stock_cfd_set_window_hdr_case` | 96 | name-medium | behaviour |   |
| `0x2d5211` | `stock_cfd_format_defaults_in_b` | 165 | name-low | looks like it |   |
| `0x2d52b6` | `stock_cfd_format_defaults_out` | 163 | name-low | looks like it |   |
| `0x2d5471` | `stock_cfd_set_stage_output_format` | 248 | name-low | looks like it |   |
| `0x2d5569` | `stock_cfd_fill_matrix_from_primaries` | 182 | name-low | looks like it |   |
| `0x2d562b` | `stock_cfd_default_colorimetry` | 70 | name-low | looks like it |   |
| `0x2d5671` | `stock_cfd_default_luminance_record` | 63 | name-medium | behaviour |   |
| `0x2d56b0` | `stock_cfd_codes_from_colorimetry_field` | 135 | name-low | looks like it |   |
| `0x2d5737` | `stock_cfd_format_from_colorimetry` | 223 | name-low | looks like it |   |
| `0x2d5816` | `stock_cfd_resolve_colorimetry` | 292 | name-low | looks like it |   |
| `0x2d593a` | `stock_cfd_transfer_from_format` | 85 | name-low | looks like it |   |
| `0x2d598f` | `stock_cfd_format_defaults_block` | 163 | name-low | looks like it |   |
| `0x2d5a3a` | `stock_picture_adjust_apply_with_defaults` | 51 | name-medium | behaviour |   |
| `0x2d5a6d` | `stock_cfd_debug_copy_params` | 238 | name-low | looks like it |   |
| `0x2d5b5b` | `stock_cfd_resolve_and_validate_all` | 3,303 | name-medium | behaviour |   |
| `0x2d6865` | `stock_cfd_clamp_picture_flags_31_32` | 24 | name-low | looks like it |   |
| `0x2d68bf` | `stock_cfd_control_records_init_auto` | 1,041 | name-low | looks like it |   |
| `0x2d6cd8` | `stock_cfd_context_defaults_init` | 489 | name-none | not recorded |   |
| `0x2d6ec1` | `stock_cfd_picture_record_init_auto_tail` | 995 | name-low | looks like it |   |
| `0x2d8562` | `stock_cfd_format_record_preset_e` | 681 | name-none | not recorded |   |
| `0x2d8bc9` | `stock_cfd_format_record_preset_b` | 731 | name-none | not recorded |   |
| `0x2d8ea4` | `stock_cfd_format_record_preset_c` | 704 | name-none | not recorded |   |
| `0x2d9164` | `stock_cfd_format_record_preset_d` | 679 | name-none | not recorded |   |
| `0x2d940b` | `stock_cfd_fixup_output_modes` | 151 | name-medium | behaviour |   |
| `0x2d94a2` | `stock_cfd_validate_input_record` | 652 | name-low | looks like it |   |
| `0x2d972e` | `stock_cfd_validate_primaries_xy` | 110 | name-low | looks like it |   |
| `0x2d979c` | `stock_cfd_validate_panel_record` | 60 | name-low | looks like it |   |
| `0x2d97d8` | `stock_cfd_validate_hdr_output_record` | 240 | name-low | looks like it |   |
| `0x2d98c8` | `stock_cfd_validate_mastering_display_record` | 164 | name-low | looks like it |   |
| `0x2d996c` | `stock_cfd_validate_luminance_record` | 116 | name-low | looks like it |   |
| `0x2d99e5` | `stock_cfd_validate_flag` | 19 | name-medium | behaviour |   |
| `0x2d99f8` | `stock_cfd_store_main_control` | 58 | name-low | looks like it |   |
| `0x2d9a32` | `stock_cfd_store_hdr_ip_params` | 77 | name-medium | behaviour |   |
| `0x2d9b0d` | `stock_cfd_store_tone_map_params` | 29 | name-medium | behaviour |   |
| `0x2d9b2a` | `stock_cfd_store_output_format_params` | 53 | name-medium | behaviour |   |
| `0x2d9b5f` | `stock_cfd_store_picture_params` | 89 | name-medium | behaviour |   |
| `0x2d9bf6` | `stock_cfd_set_output_flag_byte` | 45 | name-medium | behaviour |   |
| `0x2d9ce9` | `stock_cfd_test_override_load` | 527 | name-medium | behaviour |   |
| `0x2d9ef8` | `stock_cfd_main_update` | 760 | name-medium | behaviour |   |
| `0x2da54f` | `stock_sample_window_average_threshold` | 484 | name-low | callers |   |
| `0x2daebc` | `stock_dlc_stretch_curve_step` | 1,132 | name-medium | behaviour |   |
| `0x2db4b0` | `stock_dlc_luma_curve_generate` | 1,556 | name-low | looks like it |   |

## Calibration

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x20806e` | `stock_xor_checksum8` | 26 | name-low | looks like it |   |
| `0x208088` | `stock_buffer_is_blank` | 56 | name-low | looks like it |   |
| `0x2080c0` | `stock_lut_record_load_default` | 125 | name-medium | behaviour |   |
| `0x20813d` | `stock_lut_record_set_byte` | 36 | name-medium | behaviour |   |
| `0x208161` | `stock_lut_record_eeprom_offset` | 22 | name-medium | behaviour |   |
| `0x208177` | `stock_matrix_record_eeprom_offset` | 25 | name-medium | behaviour |   |
| `0x2081eb` | `stock_matrix_record_set_coeff` | 31 | name-medium | behaviour |   |
| `0x20820a` | `stock_backlight_curve_eeprom_offset` | 17 | name-medium | behaviour |   |
| `0x20827f` | `stock_matrix_record_save` | 110 | name-medium | behaviour |   |
| `0x2082ed` | `stock_factory_lut_record_write` | 78 | name-medium | behaviour |   |
| `0x20833b` | `stock_factory_colour_record_save` | 66 | name-medium | behaviour |   |
| `0x2088ad` | `stock_window_solid_colour_set` | 372 | name-low | looks like it |   |
| `0x208a21` | `stock_frame_colour_force` | 446 | name-low | looks like it |   |
| `0x208bdf` | `stock_factory_colour_upload_commands` | 799 | name-low | looks like it |   |
| `0x20ada5` | `stock_post_lut_load` | 177 | name-low | looks like it |   |
| `0x20b106` | `stock_window_packed_lut_load_channel` | 644 | name-medium | behaviour |   |
| `0x20b38a` | `stock_window_packed_lut_load` | 231 | name-medium | behaviour |   |
| `0x20b705` | `stock_cal_slot_base_eeprom_offset` | 19 | name-medium | behaviour |   |
| `0x20b718` | `stock_cal_slot_grid_eeprom_offset` | 20 | name-low | looks like it |   |
| `0x20b77b` | `stock_cal_slot_grid_invalidate` | 30 | name-medium | behaviour |   |
| `0x20b799` | `stock_cal_slot_summary_write` | 69 | name-low | looks like it |   |
| `0x20b7de` | `stock_cal_slot_lut_record_save` | 81 | name-medium | behaviour |   |
| `0x20b82f` | `stock_cal_slot_summary_read` | 69 | name-low | looks like it |   |
| `0x20b874` | `stock_cal_slot_summaries_load` | 50 | name-medium | behaviour |   |
| `0x20b8a6` | `stock_cal_slot_erase` | 120 | name-medium | behaviour |   |
| `0x20b91e` | `stock_cal_slots_erase_all` | 120 | name-low | looks like it |   |
| `0x20ba0c` | `stock_uniformity_grid_pack_and_flatten` | 147 | name-medium | behaviour |   |
| `0x20ba9f` | `stock_apply_calibration_record` | 1,268 | name-low | looks like it |   |
| `0x23441a` | `stock_uniformity_grid_checksum` | 45 | name-low | looks like it |   |
| `0x23444b` | `stock_uniformity_grid_clear` | 75 | name-medium | behaviour |   |
| `0x234586` | `stock_uniformity_grid_replicate_levels` | 65 | name-low | looks like it |   |
| `0x2345c7` | `stock_uniformity_grid_set_default` | 53 | name-low | looks like it |   |
| `0x2345fc` | `stock_uniformity_grid_data_xor` | 50 | name-medium | behaviour |   |
| `0x234642` | `stock_uniformity_context_init` | 419 | name-medium | behaviour |   |
| `0x2347e5` | `stock_uniformity_cell_samples_gather` | 291 | name-low | looks like it |   |
| `0x234b1d` | `stock_uniformity_grid_eeprom_read_data` | 25 | name-medium | behaviour |   |
| `0x234e97` | `stock_uniformity_grid_decode` | 483 | name-medium | behaviour |   |
| `0x23507a` | `stock_uniformity_grid_load_eeprom` | 303 | name-medium | behaviour |   |
| `0x23522b` | `stock_demura_grid_geometry_and_load` | 911 | name-low | looks like it |   |
| `0x2355ba` | `stock_uniformity_grid_write_hw` | 92 | name-medium | behaviour |   |
| `0x235629` | `stock_uniformity_grid_decode_compressed` | 610 | name-none | not recorded |   |
| `0x23e0f7` | `stock_uniformity_factory_grid_load` | 252 | name-medium | behaviour |   |
| `0x23e5a2` | `stock_window_gamma_lut_load_12bit` | 146 | name-medium | behaviour |   |
| `0x23e634` | `stock_window_gamma_lut_load_14bit` | 146 | name-medium | behaviour |   |
| `0x2678a8` | `stock_is_preset_color_space_cal` | 158 | name-low | looks like it |   |
| `0x267974` | `stock_is_preset_color_space_dci_p3` | 115 | name-low | looks like it |   |
| `0x2679e7` | `stock_is_preset_color_space_rec2020` | 115 | name-low | looks like it |   |
| `0x268ed0` | `stock_six_axis_saturation_apply` | 452 | name-low | looks like it |   |
| `0x26998e` | `stock_six_axis_hue_apply` | 506 | name-low | looks like it |   |
| `0x270231` | `stock_color_settings_reset` | 2,401 | name-low | looks like it |   |
| `0x280b4b` | `stock_factory_rgb_gain_triplets_get_set` | 629 | name-medium | behaviour |   |
| `0x280f47` | `stock_factory_luminance_level_access` | 1,084 | name-low | looks like it |   |
| `0x2c4d1f` | `stock_xc_3dlut_download` | 4,701 | name-low | looks like it |   |
