# Functions: start-up, memory, sound and library

Part of the [function reference](../functions.md) for the Dell UP2718Q's program M2T102. Sorted by address. A row without a prototype is an address and a name only. The names are mostly unproven: read the function before relying on one.

† touches HDMI or DisplayPort input registers that are closed as a precaution. ‡ in code that drives the backlight: a wrong call or change can harm the hardware.

## Start-up

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2106d7` | `stock_mainloop_deferred_actions` | 1,587 | name-medium | behaviour |   |
| `0x21f260` | `stock_boot_chiptop_clock_bits_init` | 1,938 | name-medium | behaviour |   |
| `0x241b07` | `stock_wake_cause_word_get` | 23 | name-medium | behaviour |   |
| `0x24565d` | `stock_irq_handlers_attach` | 83 | name-medium | behaviour |   |
| `0x26438b` | `stock_per_second_housekeeping` | 1,917 | name-medium | behaviour |   |
| `0x2716f3` | `stock_soft_power_off` | 423 | name-medium | behaviour |   |
| `0x27e81f` | `stock_mainloop_picture_usb_tick` | 455 | name-medium | behaviour |   |
| `0x27e9e6` | `stock_mainloop_state_init` | 170 | name-medium | behaviour |   |
| `0x280e04` | `stock_run_deferred_reset_and_hdr_requests` | 323 | name-medium | behaviour |   |
| `0x29db50` | `stock_soft_timer_counters_clear` | 58 | name-medium | behaviour |   |
| `0x29de99` | `stock_tick_timer_create` | 26 | name-medium | its texts |   |
| `0x29df44` | `stock_irq_handlers_register_boot` | 55 | name-medium | behaviour |   |
| `0x29fa47` | `stock_boot_logo_partition_register` | 256 | name-medium | behaviour |   |
| `0x29fb47` | `stock_boot_logo_partition_load` | 272 | name-medium | behaviour |   |
| `0x2b0423` | `stock_cpu_clock_change` | 40 | name-low | looks like it |   |
| `0x2b06bb` | `stock_cpu_clock_get_hz` | 168 | name-medium | behaviour |   |
| `0x2b0763` | `stock_cpu_clock_set_hz` | 226 | name-low | looks like it |   |

## Memory

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x29f0de` | `stock_resource_heap_reset` | 17 | name-medium | behaviour |   |
| `0x29f900` | `stock_gfx_image_alloc_register` | 71 | name-medium | behaviour |   |
| `0x2b04c3` | `stock_alloc_flushed` | 44 | name-low | looks like it |   |

## Unpacking

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x233bbf` | `stock_prefix_sum_s32` | 127 | tested | see the header | `void (int *a, int n)` |
| `0x233c63` | `stock_simple9_unpack_word` | 1,938 | name-low | looks like it |   |
| `0x2e069e` | `stock_zlib_inflate_blocks` | 1,476 | name-medium | library match |   |
| `0x2e0c62` | `stock_inflate_state_free` | 450 | name-low | callers |   |
| `0x2e1054` | `stock_inflate_dynamic_blocks_tail` | 820 | name-medium | its texts |   |
| `0x2e154a` | `stock_zlib_inflate_codes` | 1,217 | name-medium | its texts |   |

## C library

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2141a4` | `stock_bit_reverse_u8` | 32 | name-low | looks like it |   |
| `0x2443ee` | `stock_floor_log2_u32` | 25 | tested | see the header | `uint32_t (uint32_t x)` |
| `0x244407` | `stock_count_trailing_zeros_u32` | 26 | tested | see the header | `uint32_t (uint32_t x)` |
| `0x244421` | `stock_popcount8` | 31 | tested | see the header | `uint32_t (uint32_t x)` |
| `0x244440` | `stock_bit_of_u8` | 28 | name-low | looks like it |   |
| `0x245b24` | `stock_delay_loop_n` | 47 | name-low | looks like it |   |
| `0x24d4ee` | `stock_max3_s32` | 24 | name-low | looks like it |   |
| `0x24d50e` | `stock_min3_s32` | 24 | name-low | looks like it |   |
| `0x26332a` | `stock_mem_equal` | 51 | tested | see the header | `uint32_t (const uint8_t *a, const uint8_t *b, uint32_t n)` |
| `0x263449` | `stock_append_crc32_be_0x414` | 71 | name-medium | behaviour |   |
| `0x266b3e` | `stock_step_wrap_u16` | 52 | name-low | looks like it |   |
| `0x2722d8` | `stock_ascii_digit_value` | 14 | name-low | looks like it |   |
| `0x27ec0a` | `stock_bswap16` | 14 | name-low | looks like it |   |
| `0x2853dc` | `stock_u32_to_u16_decimal` | 79 | tested | see the header | `uint32_t (uint32_t v, uint8_t *buf, uint32_t width)` |
| `0x29dfac` | `stock_memset_sync` | 111 | name-low | looks like it |   |
| `0x29e01b` | `stock_memcpy_sync` | 241 | name-low | looks like it |   |
| `0x2b408f` | `stock_cos_degrees_q10` | 71 | tested | see the header | `short (int deg)` |
| `0x2b40d6` | `stock_sin_degrees_q10` | 71 | tested | see the header | `short (int deg)` |
| `0x2b515b` | `stock_zero_32_bytes` | 26 | tested | see the header | `uint32_t * (uint32_t *p)` |
| `0x2bb96d` | `stock_det3x3_s64` | 305 | name-low | looks like it |   |
| `0x2ccb6a` | `stock_sum_u32_range` | 30 | tested | see the header | `uint32_t (const uint32_t *a, uint16_t lo, uint16_t hi)` |
| `0x2d6842` | `stock_clamp_u16_in_place` | 31 | name-low | looks like it |   |
| `0x2df938` | `stock_memset` | 21 | tested | see the header | `void * (void *dst, int c, uint32_t n)` |
| `0x2e46bc` | `stock_memcmp` | 72 | tested | see the header | `int (const void *a, const void *b, uint32_t n)` |
| `0x2e4704` | `stock_memcpy` | 89 | tested | see the header | `void * (void *dst, const void *src, uint32_t n)` |
| `0x2e475d` | `stock_strcpy` | 81 | tested | see the header | `char * (char *dst, const char *src)` |
| `0x2e47ae` | `stock_strlen` | 64 | tested | see the header | `uint32_t (const char *s)` |
| `0x2e491a` | `stock_strtol_reent_wrapper` | 22 | name-medium | behaviour |   |
| `0x2e4982` | `stock_cmpdi2` | 28 | name-low | looks like it |   |
| `0x2e4a37` | `stock_fixunssfdi` | 125 | name-low | looks like it |   |
| `0x2e4ab4` | `stock_floatdisf` | 169 | name-high | behaviour |   |
| `0x2e4b5d` | `stock___fixunsdfdi` | 121 | name-low | looks like it |   |
| `0x2e71ee` | `stock_libm_sin` | 215 | name-low | looks like it |   |

## Timers, interrupts and locks

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x242a19` | `stock_lock_counter_increment` | 16 | name-medium | behaviour |   |
| `0x245af8` | `stock_countdown_46bb66_wait` | 22 | name-medium | behaviour |   |
| `0x2a4449` | `stock_char_device_close` | 50 | name-medium | behaviour |   |
| `0x2b03d3` | `stock_tick_timer_start` | 42 | name-medium | behaviour |   |
| `0x2b1210` | `stock_menuload_mutex_release` | 12 | name-medium | behaviour |   |
| `0x2b121c` | `stock_menuload_mutex_obtain` | 16 | name-medium | behaviour |   |
| `0x2deda7` | `stock_irq_dispatch` | 254 | name-medium | behaviour |   |
| `0x2deea7` | `stock_irq_register_handler` | 25 | tested | see the header | `uint32_t (uint32_t n, uint32_t handler)` |
| `0x2deedb` | `stock_irq_mask_all` | 162 | name-medium | behaviour |   |
| `0x2def89` | `stock_in_interrupt_context` | 29 | tested | see the header | `uint32_t (void)` |
| `0x2e3016` | `stock_soft_timer_set_period` | 24 | tested | see the header | `uint32_t (uint32_t period, uint32_t id)` |
| `0x2e3189` | `stock_timer_alloc_slot` | 108 | name-medium | behaviour |   |

## Dispatch

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2114d8` | `stock_port_kind_minus_one_mod8` | 54 | name-low | behaviour |   |
| `0x21eca4` | `stock_window_pipe_source_register_base` | 131 | name-low | looks like it |   |

## Debug printing

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x2cbd6d` | `stock_color_format_debug_names` | 306 | name-low | looks like it |   |
| `0x2df287` | `stock_format_core_buffer_copy` | 281 | name-low | looks like it |   |
| `0x2df974` | `stock_assert_fail` | 31 | read-high | see the header | `noreturn void (const char *file, uint32_t line)` |

## Fault handling

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x245a65` | `stock_wait_busy_flag_clear_set_timeout` | 30 | name-low | looks like it |   |
| `0x245a83` | `stock_wait_busy_window_ready_with_timeout` | 117 | name-low | looks like it |   |

## Sound

| Address | Name | Bytes | How sure | Name rests on | Prototype |
| --- | --- | --- | --- | --- | --- |
| `0x20d714` | `stock_audio_mute_state_clear` | 36 | name-medium | behaviour |   |
| `0x20d738` | `stock_audio_input_code_get` | 26 | name-medium | behaviour |   |
| `0x20d754` | `stock_audio_112d00_bit15_get` | 42 | tested | see the header | `uint32_t (void)` |
| `0x20d979` | `stock_audio_mute_reason_b_update` | 446 | name-medium | behaviour |   |
| `0x20db37` | `stock_audio_volume_restore` | 445 | name-medium | behaviour |   |
| `0x20dcf4` | `stock_audio_volume_mute` | 394 | name-medium | behaviour |   |
| `0x20de7e` | `stock_audio_volume_apply_mute` | 11 | name-medium | behaviour |   |
| `0x20de89` | `stock_audio_mute_reason_update` | 377 | name-medium | behaviour |   |
| `0x20e016` | `stock_audio_input_select` | 110 | name-medium | behaviour |   |
| `0x20e3a8` | `stock_audio_112d00_enable` | 74 | name-medium | behaviour |   |
| `0x20e748` | `stock_audio_route_for_source` | 341 | name-medium | behaviour |   |
| `0x20e9bf` | `stock_audio_output_mode_apply` | 1,061 | name-medium | behaviour |   |
| `0x20f3be` | `stock_audio_block_init` | 24 | name-medium | behaviour |   |
| `0x20f3d6` | `stock_audio_route_code_compute` | 252 | name-medium | behaviour |   |
| `0x20f4d2` | `stock_audio_route_update` | 100 | name-medium | behaviour |   |
| `0x20f536` | `stock_audio_route_poll` | 44 | name-medium | behaviour |   |
| `0x20f562` | `stock_audio_coef_table_load` | 226 | name-medium | behaviour |   |
| `0x20f644` | `stock_audio_init` | 38 | name-medium | behaviour |   |
| `0x2155e3` | `stock_dprx_audio_channels_read` | 104 | name-medium | behaviour |   |
| `0x216647` | `stock_dp_audio_sample_rate_code` | 441 | name-medium | behaviour |   |
| `0x218146` | `stock_hdmi_audio_sample_rate_khz` † | 339 | name-medium | behaviour |   |
| `0x27c8bd` | `stock_audio_route_enable` | 218 | name-medium | behaviour |   |
