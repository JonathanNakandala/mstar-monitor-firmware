# Functions: hardware access, flash and settings memory

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Hardware access

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x20ede4` | `stock_bank_112b_112d_init` | 1,498 | name-low | looks like it |   |
| `0x21124c` | `stock_indirect_bus_write_u16` | 86 | name-medium | behaviour |   |
| `0x2112a2` | `stock_indirect_bus_write_u32_4ffc` | 68 | name-medium | behaviour |   |
| `0x2112e6` | `stock_indirect_bus_read_u16` | 82 | name-medium | behaviour |   |
| `0x2119d5` | `stock_port_phy_blocks_init` | 183 | name-medium | behaviour |   |
| `0x21451f` | `stock_port_phy_bit7_set` | 94 | name-medium | behaviour |   |
| `0x21fa0e` | `stock_boot_chip_register_init_two_variants` ‡ | 2,607 | name-low | looks like it |   |
| `0x23c283` | `stock_ld_spi_buffer_address` | 104 | name-low | looks like it |   |
| `0x23c438` | `stock_ld_set_spi_buffer_address` | 105 | name-low | looks like it |   |
| `0x23c5ef` | `stock_mspi_reg101192_bit6_set` | 23 | name-medium | behaviour |   |
| `0x23c61d` | `stock_mspi_set_clock_gen` | 35 | name-low | looks like it |   |
| `0x23d524` | `stock_ld_dma_start` ‡ | 14 | name-medium | behaviour |   |
| `0x240690` | `stock_pwm_channel_from_mask` | 183 | name-low | looks like it |   |
| `0x240747` | `stock_pwm_period_get` | 51 | name-medium | behaviour |   |
| `0x24077a` | `stock_pwm_phase_get` | 51 | name-medium | behaviour |   |
| `0x2407ad` | `stock_pwm_set_103ccd_bit0` | 66 | name-medium | behaviour |   |
| `0x2407ef` | `stock_pwm_output_enable_set` | 436 | name-medium | behaviour |   |
| `0x2409a3` | `stock_pwm_set_polarity_or_mode` | 148 | name-medium | behaviour |   |
| `0x240a37` | `stock_pwm_write_duty_count` | 253 | name-medium | behaviour |   |
| `0x240b34` | `stock_pwm_set_duty8` | 129 | name-medium | behaviour |   |
| `0x240bb5` | `stock_pwm_phase_shift_set` | 168 | name-medium | behaviour |   |
| `0x240c5d` | `stock_pwm_set_frequency` | 342 | name-medium | behaviour |   |
| `0x240db3` | `stock_pwm_set_sync_mode` | 509 | name-medium | behaviour |   |
| `0x240fb0` | `stock_pwm_channel_configure` | 108 | name-low | looks like it |   |
| `0x2411ec` | `stock_set_group_102f_40902b_registers` | 234 | name-medium | behaviour |   |
| `0x241952` | `stock_pwm_boot_init` | 103 | name-low | looks like it |   |
| `0x241b1e` | `stock_boot_trim_search` | 375 | name-medium | behaviour |   |
| `0x241c95` | `stock_mainloop_mirror_state_to_indirect_regs` | 1,690 | name-medium | behaviour |   |
| `0x24232f` | `stock_mmio_alias_read_u8` | 12 | name-medium | behaviour |   |
| `0x242402` | `stock_riu_read_u8` | 117 | tested | see the header | `uint32_t (uint32_t reg)` |
| `0x242477` | `stock_riu_write_u8` | 244 | tested | see the header | `void (uint32_t reg, uint32_t val)` |
| `0x24256b` | `stock_riu_update_bits_u8_locked` | 216 | name-medium | behaviour |   |
| `0x242643` | `stock_riu_read_u16` | 49 | tested | see the header | `uint32_t (uint32_t reg)` |
| `0x242674` | `stock_riu_write_u16` | 43 | tested | see the header | `void (uint32_t reg, uint32_t val)` |
| `0x24269f` | `stock_riu_write_masked_u8_locked` | 213 | tested | see the header | `void (uint32_t reg, uint32_t val, uint32_t mask)` |
| `0x242774` | `stock_sar_adc_read` | 131 | name-medium | behaviour |   |
| `0x24280e` | `stock_riu_write_masked_u16_locked` | 58 | tested | see the header | `void (uint32_t reg, uint32_t val, uint32_t mask)` |
| `0x242848` | `stock_reg_read24` | 68 | name-low | looks like it |   |
| `0x24288c` | `stock_reg_write_u24` | 59 | tested | see the header | `void (uint32_t reg, uint32_t val)` |
| `0x2428c7` | `stock_reg_write24_masked` | 83 | name-low | looks like it |   |
| `0x24291a` | `stock_reg_read32` | 90 | name-low | looks like it |   |
| `0x242974` | `stock_riu_write_u32` | 69 | name-low | looks like it |   |
| `0x2429b9` | `stock_reg_write_masked_u32` | 96 | name-low | looks like it |   |
| `0x242a33` | `stock_queued_reg_write_u16` | 78 | name-medium | behaviour |   |
| `0x242a81` | `stock_queued_reg_write_u8_masked` | 24 | name-medium | behaviour |   |
| `0x242a99` | `stock_queued_reg_write_u32` | 126 | name-medium | behaviour |   |
| `0x242b17` | `stock_queued_reg_write_u16_direct` | 71 | name-medium | behaviour |   |
| `0x242b5e` | `stock_queued_reg_write_u8` | 28 | name-medium | behaviour |   |
| `0x242b7a` | `stock_queued_reg_set_clear_bits` | 63 | name-medium | behaviour |   |
| `0x2451e0` | `stock_ld_spi_dma_frame_step` | 679 | name-none | not recorded |   |
| `0x247695` | `stock_periph_regs_1380_instance_init` | 1,526 | name-medium | behaviour |   |
| `0x24999f` | `stock_gpio_42c_bit0_on` | 34 | name-low | looks like it |   |
| `0x24f537` | `stock_dbk_vwidth_apply` | 1,004 | name-low | looks like it |   |
| `0x24f923` | `stock_dbk_hwidth_apply` | 943 | name-low | looks like it |   |
| `0x264b08` | `stock_power_led_update` | 44 | name-low | looks like it |   |
| `0x27c3d9` | `stock_usb_select_toggle` | 84 | name-low | looks like it |   |
| `0x27c42d` | `stock_usb_detect_sample` | 89 | name-medium | behaviour |   |
| `0x27c486` | `stock_update_power_gpio` | 171 | name-medium | behaviour |   |
| `0x27c67b` | `stock_usb_upstream_route` | 195 | name-medium | behaviour |   |
| `0x27c73e` | `stock_usb_upstream_poll` | 311 | name-medium | behaviour |   |
| `0x27c879` | `stock_usb_switch_command` | 68 | name-low | looks like it |   |
| `0x27f249` | `stock_smart_hdr_output_gpio_pwm_control` | 537 | name-medium | behaviour |   |
| `0x27f462` | `stock_i2c_scl_low` | 95 | name-low | looks like it |   |
| `0x27f583` | `stock_i2c_sda_low` | 99 | name-low | looks like it |   |
| `0x27f649` | `stock_ddc_bitbang_release` | 108 | name-medium | behaviour |   |
| `0x27f6c9` | `stock_ddc_bus_select` | 343 | name-medium | behaviour |   |
| `0x27fdf0` | `stock_i2c_bitbang_delay` | 38 | name-low | looks like it |   |
| `0x27fe16` | `stock_i2c_read_byte` | 132 | name-low | looks like it |   |
| `0x27febc` | `stock_i2c_wait_ack` | 73 | name-low | looks like it |   |
| `0x27ff05` | `stock_i2c_write_byte` | 125 | name-low | looks like it |   |
| `0x27ff82` | `stock_i2c_start_write_byte` | 50 | name-low | looks like it |   |
| `0x27ffb4` | `stock_i2c_eeprom_set_address` | 100 | name-low | looks like it |   |
| `0x280475` | `stock_i2c_eeprom_read` | 151 | name-low | looks like it |   |
| `0x29e174` | `stock_bdma_type_to_device_pair` | 158 | name-medium | behaviour |   |
| `0x29e9d7` | `stock_bdma_copy_by_type` | 187 | name-medium | behaviour |   |
| `0x2a2ca9` | `stock_bdma_check_devices` | 94 | name-low | looks like it |   |
| `0x2a2d1f` | `stock_bdma_device_config` | 58 | name-medium | behaviour |   |
| `0x2a2dcc` | `stock_bdma_run_job` | 399 | name-low | looks like it |   |
| `0x2a33af` | `stock_bdma_transfer_simple` | 169 | name-low | looks like it |   |
| `0x2a3726` | `stock_bdma_device_width_code` | 41 | name-low | looks like it |   |
| `0x2a374f` | `stock_bdma_set_source_config` | 38 | name-medium | behaviour |   |
| `0x2a3868` | `stock_bdma_set_width_nibble` | 36 | name-medium | behaviour |   |
| `0x2a3911` | `stock_bdma_trigger` | 30 | name-medium | behaviour |   |
| `0x2a39d4` | `stock_bdma_clear_status` | 27 | name-medium | behaviour |   |
| `0x2a39ef` | `stock_bdma_debug_dump_stub` | 39 | name-medium | behaviour |   |
| `0x2a416f` | `stock_mmio_regions_init` | 150 | name-medium | behaviour |   |
| `0x2a429b` | `stock_mmio_module_region_kind` | 242 | name-medium | behaviour |   |
| `0x2a438d` | `stock_mmio_region_by_kind` | 82 | name-medium | behaviour |   |
| `0x2a45eb` | `stock_table_find_index_37f814` | 32 | name-medium | behaviour |   |
| `0x2a46ee` | `stock_boot_protect_window_write` | 423 | name-low | looks like it |   |
| `0x2af4d9` | `stock_gop_reg_read_u16` | 194 | name-medium | behaviour |   |
| `0x2af646` | `stock_gop_reg_write_u16` | 321 | name-medium | behaviour |   |
| `0x2af85b` | `stock_riu_write16_indexed_masked` | 59 | name-medium | behaviour |   |
| `0x2af896` | `stock_riu_write32_mapped` | 112 | name-medium | behaviour |   |
| `0x2b0d91` | `stock_queued_reg_write_masked` | 201 | name-medium | behaviour |   |
| `0x2b134d` | `stock_reg_write16_masked_locked` | 76 | name-medium | behaviour |   |
| `0x2b1399` | `stock_reg_read16_locked` | 60 | name-medium | behaviour |   |
| `0x2b13ed` | `stock_riu_read8_direct` | 67 | tested | see the header | `uint32_t (uint32_t reg)` |
| `0x2b1430` | `stock_riu_write8_direct` | 64 | tested | see the header | `void (uint32_t reg, uint32_t val)` |
| `0x2b1470` | `stock_riu_read16_direct` | 49 | tested | see the header | `uint32_t (uint32_t reg)` |
| `0x2b14cc` | `stock_riu_write8_masked_direct` | 60 | tested | see the header | `void (uint32_t reg, uint32_t val, uint32_t mask)` |
| `0x2b1508` | `stock_riu_write16_masked_direct` | 58 | tested | see the header | `void (uint32_t reg, uint32_t val, uint32_t mask)` |
| `0x2b15d2` | `stock_xc_bank_base_by_flag` | 38 | name-medium | behaviour |   |
| `0x2ba298` | `stock_reg_handle_make` | 63 | name-medium | behaviour |   |
| `0x2ba2d7` | `stock_reg_handle_high_byte` | 51 | name-medium | behaviour |   |
| `0x2ba30a` | `stock_reg_handle_make_window` | 51 | name-medium | behaviour |   |
| `0x2cdfd6` | `stock_reg16_read_masked` | 27 | name-medium | behaviour |   |
| `0x2cdff1` | `stock_reg16_read` | 16 | name-medium | behaviour |   |
| `0x2cf0c2` | `stock_cfd_reg_handle` | 63 | name-medium | behaviour |   |
| `0x2cf117` | `stock_reg_read_discard_return_arg` | 26 | name-medium | behaviour |   |
| `0x2cf131` | `stock_sc_blank_bit_test_always_true` | 81 | name-medium | behaviour |   |
| `0x2cf201` | `stock_reg16_write_bit` | 70 | name-low | looks like it |   |
| `0x2df09c` | `stock_dcache_flush` | 110 | read-high | see the header | `void (void *address, uint32_t length)` |

## Flash chip

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2467ca` | `stock_flash_desc_copy` | 81 | name-medium | behaviour |   |
| `0x246825` | `stock_spi_nand_address_translate` | 202 | name-medium | behaviour |   |
| `0x2468ef` | `stock_spi_flash_desc_command_run` | 709 | name-none | not recorded |   |
| `0x246bb4` | `stock_wait_spi_ready_poll` | 138 | name-medium | behaviour |   |
| `0x246d28` | `stock_flash_cmd_24` | 273 | name-medium | behaviour |   |
| `0x246e39` | `stock_spi_flash_write_status_issi` | 793 | name-low | looks like it |   |
| `0x247152` | `stock_flash_read_status` | 434 | name-low | looks like it |   |
| `0x247304` | `stock_spi_nand_page_program` | 455 | name-none | not recorded |   |
| `0x2474cb` | `stock_spi_nand_page_read` | 458 | name-none | not recorded |   |
| `0x247c8b` | `stock_spi_flash_status_clear_if_set` | 67 | name-medium | behaviour |   |
| `0x247cce` | `stock_spi_flash_status_set_e0_c0` | 70 | name-medium | behaviour |   |
| `0x247d14` | `stock_spi_flash_status_set_94` | 100 | name-medium | behaviour |   |
| `0x247db8` | `stock_spi_flash_status_protect_by_device` | 305 | name-medium | behaviour |   |
| `0x247ee9` | `stock_spi_flash_status_protect_e8` | 64 | name-low | looks like it |   |
| `0x247f69` | `stock_spi_flash_protect_apply` | 172 | name-medium | behaviour |   |
| `0x248015` | `stock_flash_status_write_variant` | 118 | name-medium | behaviour |   |
| `0x24808b` | `stock_flash_unprotect_by_vendor` | 237 | name-medium | behaviour |   |
| `0x248178` | `stock_spi_nand_block_erase` | 576 | name-low | looks like it |   |
| `0x2483b8` | `stock_spi_flash_sector_erase` | 632 | name-none | not recorded |   |
| `0x2487c8` | `stock_flash_cmd_4b_read_byte` | 327 | name-low | looks like it |   |
| `0x24890f` | `stock_spi_controller_fixed_transaction` | 358 | name-medium | behaviour |   |
| `0x248a75` | `stock_flash_probe_winbond` | 414 | name-medium | behaviour |   |
| `0x248c13` | `stock_flash_probe_amic` | 341 | name-low | looks like it |   |
| `0x248d68` | `stock_spi_flash_id_is_vendor_1c` | 341 | name-low | looks like it |   |
| `0x248ebd` | `stock_spi_flash_id_is_vendor_c2` | 341 | name-low | looks like it |   |
| `0x249012` | `stock_spi_flash_id_is_vendor_bf` | 341 | name-low | looks like it |   |
| `0x249167` | `stock_flash_probe_issi_pmc` | 427 | name-medium | behaviour |   |
| `0x2493d6` | `stock_spi_flash_chip_select` | 97 | name-medium | behaviour |   |
| `0x249437` | `stock_spi_flash_load_chip_params` | 108 | name-medium | behaviour |   |
| `0x2494a3` | `stock_spi_flash_identify` | 774 | name-low | looks like it |   |
| `0x29e212` | `stock_flash_read` | 39 | read-high | see the header | `uint32_t (uint32_t flash_offset, void *destination, uint32_t length)` |
| `0x29eb2a` | `stock_flash_read_checked` | 122 | name-medium | its texts |   |
| `0x2a3b24` | `stock_flash_read_wrapper` | 16 | read-high | see the header | `uint32_t (uint32_t flash_offset, uint32_t length, void *destination)` |
| `0x2a3b34` | `stock_serflash_init` | 249 | name-medium | its texts |   |
| `0x2a3c76` | `stock_stub_flash_wait_true_b` | 4 | name-low | looks like it |   |
| `0x2a3c7a` | `stock_stub_flash_wait_true_a` | 4 | name-low | looks like it |   |
| `0x2a3c7e` | `stock_serflash_wait_write_done_stubbed` | 61 | name-medium | its texts |   |
| `0x2a40cf` | `stock_serflash_chip_info_load` | 92 | name-medium | behaviour |   |

## Settings memory

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x20bf93` | `stock_cal_slot_load_and_apply` | 299 | name-medium | behaviour |   |
| `0x2427f7` | `stock_reg_broadcast_mask_set` | 23 | name-low | looks like it |   |
| `0x2448e0` | `stock_delay_units_232` | 59 | name-low | looks like it |   |
| `0x24497f` | `stock_eeprom_i2c_read_byte` | 241 | name-low | looks like it |   |
| `0x244b40` | `stock_eeprom_i2c_write_bytes` | 70 | name-low | looks like it |   |
| `0x244b86` | `stock_eeprom_i2c_stop` | 100 | name-low | looks like it |   |
| `0x244bea` | `stock_eeprom_i2c_read_bytes` | 81 | name-low | looks like it |   |
| `0x244c3b` | `stock_eeprom_i2c_bus_recover` | 152 | name-medium | behaviour |   |
| `0x244d60` | `stock_eeprom_i2c_address` | 150 | name-medium | behaviour |   |
| `0x244df6` | `stock_eeprom_read_block_debug_print` | 378 | name-medium | its texts |   |
| `0x244f70` | `stock_eeprom_write` | 397 | name-medium | behaviour |   |
| `0x2497ba` | `stock_eeprom_read_u8` | 15 | name-low | looks like it |   |
| `0x2497c9` | `stock_eeprom_write_protected` | 100 | name-medium | behaviour |   |
| `0x24982d` | `stock_eeprom_write_u16` | 90 | name-medium | behaviour |   |
| `0x249887` | `stock_eeprom_write_u8` | 90 | name-medium | behaviour |   |
| `0x249b35` | `stock_eeprom_load_range` | 90 | name-medium | behaviour |   |
| `0x249b8f` | `stock_eeprom_write_changed` | 280 | name-low | looks like it |   |
| `0x249ca7` | `stock_eeprom_save_range` | 269 | name-medium | behaviour |   |
| `0x2616c5` | `stock_service_fields_ceb_cec_default_save` | 22 | name-low | looks like it |   |
| `0x264c1b` | `stock_settings_sanitize_clamp` | 3,555 | name-medium | behaviour |   |
| `0x265ae0` | `stock_save_settings_c3b_and_flags` | 714 | name-low | looks like it |   |
| `0x265daa` | `stock_save_all_settings` | 22 | name-low | looks like it |   |
| `0x265dcf` | `stock_default_option_flags` | 702 | name-medium | behaviour |   |
| `0x26608d` | `stock_eeprom_is_initialised` | 40 | name-medium | behaviour |   |
| `0x2660d8` | `stock_load_settings_c3b_and_flags` | 714 | name-medium | behaviour |   |
| `0x2663ad` | `stock_default_block_17eb_init` | 63 | name-low | looks like it |   |
| `0x2663ec` | `stock_default_contrast_init` | 76 | name-low | looks like it |   |
| `0x266438` | `stock_default_picture_records_init` | 78 | name-low | looks like it |   |
| `0x266486` | `stock_default_settings_block_init` | 23 | name-medium | behaviour |   |
| `0x2664b4` | `stock_settings_boot_load` | 513 | name-medium | behaviour |   |
| `0x2677e1` | `stock_current_profile_byte0` | 41 | name-medium | behaviour |   |
| `0x267a5a` | `stock_effective_brightness` | 319 | name-medium | behaviour |   |
| `0x26be87` | `stock_reset_pip_defaults` | 111 | name-medium | behaviour |   |
| `0x26bef6` | `stock_save_settings_and_mark` | 26 | name-medium | behaviour |   |
| `0x2700e6` | `stock_reset_other_defaults` | 152 | name-medium | behaviour |   |
| `0x270b92` | `stock_factory_reset_user_settings` | 1,508 | name-low | looks like it |   |
| `0x2725cc` | `stock_set_usb_input_a` | 40 | name-medium | behaviour |   |
| `0x27fdb5` | `stock_delay_units_232x4us` | 59 | name-low | looks like it |   |
| `0x2d1c70` | `stock_clamp_low6_field_to_max` | 29 | name-medium | behaviour |   |
