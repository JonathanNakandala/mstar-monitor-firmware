/* Written by compiler/patchkit/gen_stock.py: edit stock/api.toml, not this file.
 * Dell UP2718Q, program M2T102, addresses in memory. A name is `stock_` plus our name for it.
 * The addresses are for one program only, sha256 1a9f57c7d185155d38977fe0568c1621f378e696e208972146a36a69d36bb7be
 * How sure we are:
 *   tested     our own C with this prototype behaves the same in the emulator
 *   exercised  called in the emulator with these arguments; the results are as expected
 *   read-*     prototype or type read from the code
 *   name-*     address and name only: no prototype, so C cannot call it
 */
#ifndef STOCK_UP2718Q_H
#define STOCK_UP2718Q_H
#include <stddef.h>
#include <stdint.h>

#define STOCK_IMAGE_SHA256 "1a9f57c7d185155d38977fe0568c1621f378e696e208972146a36a69d36bb7be"

struct stock_source_record {
    uint32_t f_0x00;  /* port id word, passed as the port argument of 0x20e81a / port-class queries (lwz 0 */
    uint32_t f_0x04;  /* flag word: bits 1-3 (mask 0xe) and bit 5 (0x20) select the port-query path in 0x2238fa */
    uint32_t f_0x08;  /* state word written by source_set_state_and_pipes (r4 value; pipes in mask +0xe get state 5, 2 or 1) */
    uint8_t f_0x0c;  /* pipe/engine index byte (used as 1<<n mask at 0x23c97c; written by pipe attach/detach) */
    uint8_t _pad0[0x1];
    uint16_t f_0x0e;  /* pipe mask halfword, set by pipe_attach_to_source/pipe_detach_from_source/window_add_second_pipe */
    uint8_t _pad1[0x2];
    uint16_t f_0x12;  /* halfword; zero means first H-period sample not stored yet, written by window_signal_reset */
    uint16_t f_0x14;  /* word written by input_table_set_words_14_16; meaning not decoded */
    uint16_t f_0x16;  /* word written by input_table_set_words_14_16 and cleared by window_signal_reset */
    uint8_t f_0x18;  /* flag byte: bit 0 = changed marker set when +0x5c or +0x5d change (0x23c93c, 0x23c958); bit 1 tested by Smart HDR gate */
    uint8_t _pad2[0x3];
    uint32_t f_0x1c;  /* flag byte: low nibble holds input_signal_status_flags, bits 3:2 = signal fault (all_windows_have_signal) */
    uint32_t f_0x20;  /* stored V period / timing word(1000+t/2)/t) */
    uint32_t f_0x24;  /* timing/mode word read by input_mode_get_word_4 and osd_draw_input_timing */
    uint32_t f_0x28;  /* capture rect word written by window_input_capture_rect_get (0x23dd4b) */
    uint32_t f_0x2c;  /* word used by window_scaling_update / pipe_capture_window_update */
    uint32_t f_0x30;  /* word used by window_scaling_update / pipe_capture_window_update / window_input_mux_setup */
    uint32_t f_0x34;  /* word written by window_signal_reset and window_set_color_format */
    uint8_t _pad3[0x8];
    uint32_t f_0x40;  /* pointer to input YCC-to-RGB coefficient table; set by window_source_csc_table_set (0x23f723) */
    uint8_t f_0x44;  /* byte; non-zero makes capture_reg_2a_adjusted_read subtract 0x20 */
    uint8_t _pad4[0x5];
    uint16_t f_0x4a;  /* halfword written by 0x23ff58 */
    uint16_t f_0x4c;  /* halfword written by 0x23ff58 */
    uint8_t _pad5[0x2];
    uint8_t f_0x50;  /* group member id byte, reset to 4 by source_group_set */
    uint8_t f_0x51;  /* group member id byte (copied into capture slot +0x11), reset to 4 */
    uint8_t f_0x52;  /* group member id byte, reset to 4 */
    uint8_t f_0x53;  /* group member id byte, reset to 4 */
    uint32_t f_0x54;  /* group member count (0 reset); layout mode 2/3/4 tested by window_scaling_setup */
    uint32_t f_0x58;  /* member index in the group (0..3), 4 when ungrouped */
    uint8_t f_0x5c;  /* cached by window_input_scan_step_a from the cable/HPD state word of 0x20e81a compared with 3 (0x23c929 sfnei 3) */
    uint8_t f_0x5d;  /* cached result of 0x2238fa(window): for port classes 0-3 via 0x22f27d, for DP via 0x20fbda (0->4, 1->2, 2->1, else 0) */
    uint8_t _pad6[0x2];
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_source_record, f_0x5d) == 0x5d, "layout");
_Static_assert(sizeof(struct stock_source_record) == 0x60, "stride");

struct stock_cfd_context {
    uint8_t f_0x00;  /* colour format code (3 = RGB 709, 0xA = YCbCr 709 per cfd_default_colorimetry */
    uint8_t f_0x01;  /* 0 = RGB / non-zero = YCbCr selector (cfd_default_colorimetry picks 3 or 0xA by it) */
    uint8_t f_0x02;
    uint8_t f_0x03;  /* flag tested by 0x2cec36 (!=1) and 0x2cf807 */
    uint8_t f_0x04;  /* flag tested by 0x2cf2c5, 0x2cec8f (==1) */
    uint8_t f_0x05;
    uint8_t f_0x06;  /* input class 1, 2 or 3 (copied from cfd_input +6 at 0x2d24f3); selects block-resolver branch */
    uint8_t f_0x07;
    uint32_t f_0x08;  /* RGB-side format code written per colorimetry selector (9,3,6,4) */
    uint8_t f_0x0c;
    uint8_t f_0x0d;
    uint8_t f_0x0e;
    uint8_t f_0x0f;
    uint32_t f_0x10;
    uint8_t f_0x14;
    uint8_t f_0x15;
    uint8_t f_0x16;
    uint8_t f_0x17;  /* valid/explicit flag set to 1 by cfd_default_colorimetry (precedes primaries code) */
    uint8_t f_0x18;  /* primaries code */
    uint8_t f_0x19;
    uint8_t f_0x1a;
    uint8_t f_0x1b;  /* valid flag (transfer) */
    uint8_t f_0x1c;  /* transfer code */
    uint8_t f_0x1d;
    uint8_t f_0x1e;
    uint8_t f_0x1f;  /* valid flag (matrix) */
    uint8_t f_0x20;  /* matrix code */
    uint8_t f_0x21;
    uint8_t f_0x22;
    uint8_t f_0x23;  /* flag ==1 selects pipeline auto value; packed into cfd_input +0x36 bit 2 */
    uint8_t f_0x24;  /* flag ==1 (pipeline); packed into cfd_input +0x36 bit 1 */
    uint8_t f_0x25;  /* flag, written by 0x2cef37 and 0x2cfe13; packed into cfd_input +0x36 bit 0 */
    uint8_t f_0x26;  /* flag ==1 (pipeline); packed into cfd_input +0x36 bit 3 */
    uint8_t f_0x27;  /* flag; block byte 0x41/0x3f/0xb/0xc auto = 1 needs it; packed into cfd_input +0x36 bit 6 */
    uint8_t f_0x28;  /* flag; block byte 0x21 auto = 1; packed into +0x36 bit 5 */
    uint8_t f_0x29;  /* flag, cleared by cfd_block_resolve_byteb (0x2d13d1); packed into +0x36 bit 4 */
    uint8_t f_0x2a;  /* flag; block byte 0x21 auto = 2; packed into +0x36 bit 7 */
    uint8_t f_0x2b;
    uint8_t f_0x2c;
    uint8_t f_0x2d;
    uint8_t f_0x2e;
    uint8_t f_0x2f;
    uint8_t f_0x30;
    uint8_t f_0x31;
    uint8_t f_0x32;
    uint8_t f_0x33;
    uint8_t f_0x34;
    uint8_t f_0x35;
    uint8_t f_0x36;  /* flag; block bytes 0x46/0x47 auto select; packed into cfd_input +0x38 */
    uint8_t _pad0[0x1];
    uint16_t f_0x38;  /* halfword scratch: result of the 0x2ce470 range check, stored by every resolver */
    uint8_t _pad1[0x2];
    uint16_t f_0x3c;  /* sub-record words (chromaticity/luminance style 16-bit values) */
    uint8_t _pad2[0x2];
    uint16_t f_0x40;
    uint8_t _pad3[0x2];
    uint16_t f_0x44;
    uint8_t _pad4[0x2];
    uint16_t f_0x48;
    uint8_t f_0x4a;
    uint8_t _pad5[0x1];
    uint16_t f_0x4c;
    uint8_t _pad6[0x2];
    uint16_t f_0x50;
    uint8_t f_0x52;
    uint8_t _pad7[0x1];
    uint8_t f_0x54;  /* byte from *(*(arg+0x20)), tested by pipeline byte 0x18 resolver (!=0) */
    uint8_t f_0x55;  /* byte from cfd_input +6; pipeline byte 4b tests ==6 */
    uint16_t f_0x56;  /* halfword from cfd_input +0x12 */
    uint8_t f_0x58;  /* byte from cfd_input +0x14; passed to 0x2bae0e / 0x2c3160 by cfd_apply_block_record */
    uint8_t _pad8[0x3];
    uint32_t f_0x5c;  /* word written at 0x2d2477 in the builder; read by 0x2cf807 */
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_cfd_context, f_0x5c) == 0x5c, "layout");

struct stock_cfd_block_record {
    uint8_t _pad0[0x6];
    uint8_t f_0x06;  /* mode byte clamped by cfd_clamp_block_modes: 6-bit value > 1 is cleared (0x2ce5b8) */
    uint8_t f_0x07;  /* mode byte clamped by cfd_clamp_block_modes: 6-bit value > 3 is cleared (0x2ce5b8) */
    uint8_t f_0x08;  /* mode byte clamped by cfd_clamp_block_modes: 6-bit value > 2 is cleared (0x2ce5b8) */
    uint8_t f_0x09;  /* mode byte clamped by cfd_clamp_block_modes: 6-bit value > 3 is cleared (0x2ce5b8) */
    uint8_t f_0x0a;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x0b;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x0c;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x0d;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t _pad1[0x13];
    uint8_t f_0x21;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t _pad2[0x5];
    uint8_t f_0x27;
    uint8_t _pad3[0xd];
    uint8_t f_0x35;
    uint8_t _pad4[0x3];
    uint8_t f_0x39;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x3a;
    uint8_t _pad5[0x3];
    uint8_t f_0x3e;
    uint8_t f_0x3f;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x40;
    uint8_t f_0x41;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x42;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x43;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x44;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x45;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x46;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x47;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x48;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x49;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
    uint8_t f_0x4a;  /* auto-resolvable byte: bit 7 clear = explicit value validated by 0x2ce470, set = auto (bits 7:6 kept, value in bits 5:0) */
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_cfd_block_record, f_0x4a) == 0x4a, "layout");

struct stock_cfd_pipeline_record {
    uint8_t _pad0[0x6];
    uint8_t f_0x06;
    uint8_t f_0x07;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t _pad1[0x3];
    uint8_t f_0x0b;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x0c;
    uint8_t f_0x0d;
    uint8_t f_0x0e;
    uint8_t f_0x0f;
    uint8_t f_0x10;
    uint8_t f_0x11;
    uint8_t f_0x12;
    uint8_t f_0x13;
    uint8_t _pad2[0x3];
    uint8_t f_0x17;
    uint8_t f_0x18;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x19;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x1a;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x1b;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t _pad3[0x13];
    uint8_t f_0x2f;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x30;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t _pad4[0x5];
    uint8_t f_0x36;
    uint8_t f_0x37;
    uint8_t f_0x38;
    uint8_t f_0x39;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x3a;
    uint8_t f_0x3b;
    uint8_t f_0x3c;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t _pad5[0xd];
    uint8_t f_0x4a;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
    uint8_t f_0x4b;  /* auto-resolvable byte (same encoding as block record); resolver named in reader list */
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_cfd_pipeline_record, f_0x4b) == 0x4b, "layout");

struct stock_cfd_input {
    uint8_t _pad0[0x6];
    uint8_t f_0x06;  /* input class 1/2/3, copied to ctx +6 and +0x55 */
    uint8_t f_0x07;
    uint8_t f_0x08;
    uint8_t f_0x09;
    uint8_t f_0x0a;
    uint8_t f_0x0b;
    uint8_t f_0x0c;
    uint8_t f_0x0d;
    uint8_t f_0x0e;
    uint8_t f_0x0f;
    uint8_t f_0x10;
    uint8_t _pad1[0x1];
    uint16_t f_0x12;  /* halfword copied to ctx +0x56 */
    uint8_t f_0x14;  /* byte copied to ctx +0x58 */
    uint8_t _pad2[0x3];
    uint8_t f_0x18;
    uint8_t f_0x19;
    uint8_t f_0x1a;
    uint8_t f_0x1b;
    uint8_t f_0x1c;
    uint8_t f_0x1d;
    uint8_t f_0x1e;
    uint8_t f_0x1f;
    uint8_t f_0x20;
    uint8_t f_0x21;
    uint8_t f_0x22;
    uint8_t f_0x23;
    uint8_t f_0x24;
    uint8_t f_0x25;
    uint8_t _pad3[0x1];
    uint8_t f_0x27;
    uint8_t f_0x28;
    uint8_t f_0x29;
    uint8_t _pad4[0x2];
    uint16_t f_0x2c;
    uint16_t f_0x2e;
    uint16_t f_0x30;
    uint16_t f_0x32;
    uint16_t f_0x34;
    uint8_t f_0x36;  /* packed flag byte written by the builder from ctx +0x25,+0x24,+0x23,+0x26,+0x29,+0x28,+0x27,+0x2a (bits 0..7) */
    uint8_t f_0x37;  /* packed flag byte written by the builder from ctx +0x2c..+0x36 bits */
    uint8_t f_0x38;  /* packed flag byte written by the builder from ctx +0x37..+0x42 bits */
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_cfd_input, f_0x38) == 0x38, "layout");

struct stock_port_record {
    uint8_t _pad0[0x2];
    uint8_t f_0x02;  /* byte written by port_hdmi_rx_enable */
    uint8_t _pad1[0xe];
    uint8_t f_0x11;  /* mode byte tested by port_record_mode_is_4_or_5 / _is_5 */
    uint8_t _pad2[0xc];
    uint16_t f_0x1e;  /* DP MSA timing halfword (dp_port_msa_timing_capture) */
    uint16_t f_0x20;  /* DP MSA timing halfword */
    uint16_t f_0x22;  /* DP MSA timing halfword; read by port_timing_is_interlaced_like */
    uint16_t f_0x24;  /* DP MSA timing halfword; read by port_timing_is_interlaced_like */
    uint16_t f_0x26;
    uint16_t f_0x28;
    uint16_t f_0x2a;
    uint16_t f_0x2c;
    uint16_t f_0x2e;
    uint16_t f_0x30;
    uint8_t _pad3[0x4];
    uint8_t f_0x36;  /* AVI colour block field 0 (read by 0x20f6e6 -> collector out+0); written by dprx_colour_format_decode */
    uint8_t f_0x37;  /* AVI colour block field 1 (out+4) */
    uint8_t f_0x38;  /* field skipped by the collector (read by 0x20f772) */
    uint8_t f_0x39;  /* AVI colour block field 2 (out+8); also written by dp_vsc_colorimetry_map */
    uint8_t f_0x3a;  /* AVI colour block field 3 (out+0xc) */
    uint8_t _pad4[0x1];
    uint8_t f_0x3c;
    uint8_t _pad5[0x1f];
    uint8_t f_0x5c;  /* packet 0xff byte (port_record_packet_ff_get) */
    uint8_t f_0x5d;  /* packet 0xff byte (port_record_packet_ff_get) */
    uint8_t _pad6[0x6];
    uint16_t f_0x64;
    uint8_t f_0x66;
    uint8_t _pad7[0x9];
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_port_record, f_0x66) == 0x66, "layout");
_Static_assert(sizeof(struct stock_port_record) == 0x70, "stride");

struct stock_window_record {
    uint8_t f_0x00;  /* in-use flag; set by window_record_init */
    uint8_t _pad0[0x3];
    uint32_t f_0x04;  /* kind word (2 tested by 0x23f4e4) */
    uint32_t f_0x08;
    uint32_t f_0x0c;
    uint32_t f_0x10;
    uint32_t f_0x14;
    uint32_t f_0x18;  /* input rectangle x / width words (+0x18..+0x1f copied by 0x240676) */
    uint32_t f_0x1c;
    uint32_t f_0x20;
    uint32_t f_0x24;
    uint8_t f_0x28;  /* source index byte into the source record array */
    uint8_t f_0x29;  /* secondary source byte (second pipe of a split window; copied by window_add_second_pipe) */
    uint16_t f_0x2a;  /* pipe mask halfword */
    uint16_t f_0x2c;  /* second pipe mask halfword (split) */
    uint8_t f_0x2e;
    uint8_t f_0x2f;
    uint8_t f_0x30;
    uint8_t _pad1[0x1];
    uint16_t f_0x32;
    uint8_t f_0x34;
    uint8_t f_0x35;  /* split-column flag, set by window_mark_split_column */
    uint8_t f_0x36;  /* split-column flag, set by window_mark_split_column */
    uint8_t f_0x37;
    uint8_t f_0x38;
    uint8_t f_0x39;
    uint8_t _pad2[0x2];
    uint32_t f_0x3c;
    uint32_t f_0x40;
    uint32_t f_0x44;
    uint32_t f_0x48;
    uint32_t f_0x4c;  /* word read by input_csc_program, set by window_yuv_flag_set */
    uint32_t f_0x50;  /* format word, set by window_format_range_set */
    uint32_t f_0x54;  /* range word, set by window_format_range_set */
    uint32_t f_0x58;
    uint32_t f_0x5c;  /* frame-buffer base word, written by frame_buffer_partition */
    uint32_t f_0x60;  /* frame-buffer base word (second set) */
    uint32_t f_0x64;  /* frame-buffer base word (third set) */
    uint32_t f_0x68;
    uint32_t f_0x6c;
    uint32_t f_0x70;
    uint32_t f_0x74;
    uint32_t f_0x78;
    uint32_t f_0x7c;
    uint8_t f_0x80;
    uint8_t f_0x81;
    uint8_t f_0x82;
    uint8_t f_0x83;
    uint32_t f_0x84;
    uint32_t f_0x88;
    uint16_t f_0x8c;
    uint16_t f_0x8e;
    uint8_t f_0x90;  /* grouped-source flag, set by window_set_byte_90 */
    uint8_t f_0x91;  /* byte read by window_engine_alloc_2 */
    uint8_t f_0x92;  /* capture slot bitmask */
    uint8_t _pad3[0x1];
    uint16_t f_0x94;
    uint16_t f_0x96;
    uint16_t f_0x98;
    uint16_t f_0x9a;
    uint8_t f_0x9c;
    uint8_t _pad4[0x3];
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_window_record, f_0x9c) == 0x9c, "layout");
_Static_assert(sizeof(struct stock_window_record) == 0xa0, "stride");

struct stock_ld_context {
    uint8_t _pad0[0x1];
    uint8_t f_0x01;  /* byte set by ld_ctx_set_byte_01 */
    uint8_t _pad1[0x8];
    uint16_t f_0x0a;  /* u16 region length/count (from LD config byte +6, added to DRAM base for second buffer 0x482210); not an enable */
    uint8_t _pad2[0x4];
    uint32_t f_0x10;  /* u32 LD DRAM block start (copy of RAM 0x48220c) */
    uint8_t _pad3[0x4];
    uint32_t f_0x18;  /* u32 word, set/get pair ld_ctx_set/get_word_0x18 */
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_ld_context, f_0x18) == 0x18, "layout");

struct stock_ld_config {
    uint32_t f_0x00;
    uint8_t _pad0[0x4];
    uint8_t f_0x08;
    uint8_t f_0x09;
    uint8_t f_0x0a;  /* zone columns (x), DMA length = +0xa * +0xb */
    uint8_t f_0x0b;  /* zone rows (y) */
    uint8_t _pad1[0x8];
    uint32_t f_0x14;
    uint32_t f_0x18;
    uint8_t f_0x1c;
    uint8_t f_0x1d;
    uint8_t f_0x1e;
    uint8_t f_0x1f;
    uint8_t f_0x20;
    uint8_t f_0x21;
    uint8_t _pad2[0x2];
    uint8_t f_0x24;  /* LD channel number: XC 2E register index (0xD8+2*ch, 0xCB+4*ch ...) */
    uint8_t f_0x25;  /* DMA SPI command byte argument */
    uint8_t f_0x26;
    uint8_t _pad3[0x15];
    uint8_t f_0x3c;  /* DMA SPI command byte argument (third) */
} __attribute__((packed, aligned(4)));
_Static_assert(__builtin_offsetof(struct stock_ld_config, f_0x3c) == 0x3c, "layout");

struct stock_osd_rect { int16_t x, y, w, h; };
/* what the draw primitive takes for text (kind 6); text_record_load fills every field but `text` */
struct stock_osd_text_record { uint8_t font, _pad0[3]; const uint16_t *text; uint32_t argb; uint8_t attr[4]; };
_Static_assert(sizeof(struct stock_osd_text_record) == 16, "layout");
struct stock_osd_draw_context { uint8_t buffer, _pad0, flags, _pad1; const struct stock_osd_rect *clip; uint8_t _pad2[4];
                                uint8_t focused, disabled; };
struct stock_zui_message { uint32_t f_0x00; uint32_t code; void *data; };  /* code 0x1e: paint, data: draw context */
struct stock_zui_window { uint8_t cls, _pad0[3]; const void *data; uint8_t init_state, _pad1[3]; uint16_t *navigation; const void *key_map; };
struct stock_zui_position { uint16_t parent, last_successor; int16_t x, y, w, h; };
struct stock_zui_style { const uint16_t *normal, *focus, *disabled; };
struct stock_zui_page {
    uint16_t window_count, _pad0;
    const struct stock_zui_window *windows;
    const void *alpha_list, *key_map;
    uint8_t _pad1[4];
    uint32_t x, y, width, height;
    uint8_t blend_enable, alpha;
    uint8_t _pad2[0x30 - 0x26];
};
_Static_assert(sizeof(struct stock_zui_window) == 20, "stride");
_Static_assert(sizeof(struct stock_zui_position) == 12, "stride");
_Static_assert(sizeof(struct stock_zui_style) == 12, "stride");
_Static_assert(sizeof(struct stock_zui_page) == 0x30, "stride");

/* ---- data ---- */
extern uint8_t stock_ld_config_block[0x50]; /* 0x3bdf6c exercised */
extern uint8_t stock_ld_led_packet[800]; /* 0x3be35a exercised */
extern uint16_t stock_ld_packet_map[384]; /* 0x3be6ee exercised */
extern volatile uint16_t stock_ld_level16; /* 0x3bea76 exercised */
extern volatile uint32_t stock_ld_power_budget; /* 0x3bea78 exercised */
extern struct stock_source_record stock_source_records[]; /* 0x3bef14 read-high, 96 B */
extern uint8_t *const stock_settings_base; /* 0x3bfd70 read-high, 4 B */
extern const struct stock_zui_window stock_osd_window_records[1221]; /* 0x3e7c14 read-high, 24420 B */
extern struct stock_zui_page stock_osd_tables[7]; /* 0x3effbc read-high, 336 B */
extern const struct stock_zui_position stock_main_page_positions[1221]; /* 0x3f18d8 read-high, 14652 B */
extern const struct stock_zui_position * stock_page_position_tables[7]; /* 0x3f67a4 read-high, 28 B */
extern const struct stock_zui_style stock_main_page_styles[1221]; /* 0x3f67c0 read-high, 14652 B */
extern const struct stock_zui_style * stock_page_style_tables[7]; /* 0x3fb68c read-high, 28 B */
extern const uint8_t stock_select_row_button_map[]; /* 0x3fdf3c read-high */
extern volatile uint16_t stock_focus_window; /* 0x3fe22c exercised, 2 B */
extern uint32_t stock_heap_break; /* 0x469cd4 read-high, 4 B */
extern volatile uint8_t stock_ddc_last_code; /* 0x46a470 read-high, 1 B */
extern volatile uint8_t stock_ddc_last_value[2]; /* 0x46a484 read-high, 2 B */
extern const struct stock_zui_window *volatile stock_page_window_list; /* 0x46a4cc exercised, 4 B */
extern const void *volatile stock_page_alpha_list; /* 0x46a4d4 exercised, 4 B */
extern const struct stock_zui_position *volatile stock_page_positions; /* 0x46a4dc exercised, 4 B */
extern volatile uint16_t stock_page_window_count; /* 0x46a4e0 exercised, 2 B */
extern const struct stock_zui_style *volatile stock_page_styles; /* 0x46a4ec exercised, 4 B */
extern volatile uint8_t stock_ld_tick_flag; /* 0x46ba06 exercised */
extern volatile uint8_t stock_ui_state; /* 0x46e088 read-high, 1 B */
extern volatile uint32_t stock_ui_page; /* 0x46e134 exercised, 4 B */
extern uint32_t *volatile stock_shown_window_bits; /* 0x46e1c0 exercised, 4 B */
extern struct stock_osd_rect stock_window_rects[2000]; /* 0x46e644 exercised, 16000 B */
extern struct stock_ld_context * stock_ld_context_ptr; /* 0x4752f0 read-high, 4 B */
extern volatile uint32_t stock_tick_ms; /* 0x483770 read-high, 4 B */
extern uint8_t stock_ddc_reply_9b[6]; /* 0x4878a3 read-high, 6 B */
extern struct stock_port_record stock_port_records[]; /* 0x487af0 read-high, 112 B */
extern uint8_t stock_pipe_records[]; /* 0x487c90 read-high, 496 B */
extern struct stock_ld_config * stock_ld_config_ptr; /* 0x4ed730 read-high, 4 B */
extern struct stock_window_record stock_window_records[]; /* 0x4ed96c read-high, 160 B */

/* ---- functions that C can call ---- */
extern void stock_hdr_normal_load(void); /* 0x20877a read-medium, 93 B */
extern uint32_t stock_audio_112d00_bit15_get(void); /* 0x20d754 tested, 42 B */
extern uint32_t stock_port_record_byte36_get(uint32_t id); /* 0x212ee6 tested, 35 B */
extern uint32_t stock_port_record_halfword64_low2_set(uint32_t id); /* 0x212fcc tested, 47 B */
extern void stock_dprx_1d1f_bit4_pulse(uint32_t port); /* 0x214307 tested, 50 B */
extern uint32_t stock_frame_type_map_to_0_4(uint32_t v); /* 0x21ba04 tested, 25 B */
extern void stock_output_static_reg_table_apply(void); /* 0x21ee65 tested, 53 B */
extern void stock_pipe_reg07_bit7_set(uint32_t on, uint32_t pipe); /* 0x21f0c9 tested, 48 B */
extern uint32_t stock_capture_span_24_28(uint32_t pipe); /* 0x2206f9 tested, 46 B */
extern uint32_t stock_capture_v_total(uint32_t pipe); /* 0x221d5e tested, 59 B */
extern uint32_t stock_source_capture_mode_code(uint32_t src, uint32_t kind, uint32_t flag); /* 0x224b49 tested, 58 B */
extern void stock_prefix_sum_s32(int *a, int n); /* 0x233bbf tested, 127 B */
extern void stock_led_send_frame(const uint16_t *led_zones); /* 0x23cdbf exercised, 1332 B */
extern void stock_ld_tick(void); /* 0x23e096 exercised, 56 B */
extern uint32_t stock_window_apply_yuv_path_blocks(uint32_t win); /* 0x23e733 tested, 55 B */
extern uint32_t stock_all_windows_freerun(void); /* 0x2416b5 tested, 38 B */
extern uint32_t stock_riu_read_u8(uint32_t reg); /* 0x242402 tested, 117 B */
extern void stock_riu_write_u8(uint32_t reg, uint32_t val); /* 0x242477 tested, 244 B */
extern uint32_t stock_riu_read_u16(uint32_t reg); /* 0x242643 tested, 49 B */
extern void stock_riu_write_u16(uint32_t reg, uint32_t val); /* 0x242674 tested, 43 B */
extern void stock_riu_write_masked_u8_locked(uint32_t reg, uint32_t val, uint32_t mask); /* 0x24269f tested, 213 B */
extern void stock_riu_write_masked_u16_locked(uint32_t reg, uint32_t val, uint32_t mask); /* 0x24280e tested, 58 B */
extern void stock_reg_write_u24(uint32_t reg, uint32_t val); /* 0x24288c tested, 59 B */
extern uint32_t stock_window_callback_set(uint32_t i, uint32_t fn); /* 0x242bb9 tested, 18 B */
extern uint32_t stock_window_callbacks_clear(void); /* 0x242bcb tested, 35 B */
extern uint32_t stock_window_get_format_range(uint32_t w, uint32_t *a, uint32_t *b); /* 0x242bee tested, 30 B */
extern uint32_t stock_window_format_range_set(uint32_t w, uint32_t a, uint32_t b); /* 0x242c0c tested, 24 B */
extern uint32_t stock_window_get_yuv_flag(uint32_t w, uint32_t *out); /* 0x242c24 tested, 24 B */
extern uint32_t stock_window_yuv_flag_set(uint32_t w, uint32_t v); /* 0x242c3c tested, 21 B */
extern uint32_t stock_window_get_byte_2f(uint32_t w, uint8_t *out); /* 0x242c51 tested, 24 B */
extern uint32_t stock_window_set_byte_34(uint32_t w, uint32_t v); /* 0x242c96 tested, 21 B */
extern uint32_t stock_window_is_yuv_path(uint32_t w); /* 0x242cc1 tested, 35 B */
extern uint32_t stock_window_is_sub_kind(uint32_t w); /* 0x242ce4 tested, 27 B */
extern void stock_source_set_state_and_pipes(uint32_t src, uint32_t state); /* 0x242fac tested, 80 B */
extern uint32_t stock_floor_log2_u32(uint32_t x); /* 0x2443ee tested, 25 B */
extern uint32_t stock_count_trailing_zeros_u32(uint32_t x); /* 0x244407 tested, 26 B */
extern uint32_t stock_popcount8(uint32_t x); /* 0x244421 tested, 31 B */
extern uint32_t stock_pq_main_tabidx_lookup(uint32_t type, uint32_t ip); /* 0x24ac5c tested, 45 B */
extern uint32_t stock_pq_main_get_stride_byte(uint32_t i); /* 0x24ae09 tested, 15 B */
extern uint32_t stock_pq_get_window_src_type(uint32_t w); /* 0x25174e tested, 18 B */
extern uint32_t stock_mem_equal(const uint8_t *a, const uint8_t *b, uint32_t n); /* 0x26332a tested, 51 B */
extern uint16_t stock_three_point_linear_map(uint16_t x, uint16_t x0, uint16_t x1, uint16_t x2, uint16_t y0, uint16_t y1, uint16_t y2); /* 0x26402a tested, 75 B */
extern uint16_t stock_contrast_curve_a(uint8_t v); /* 0x2640e2 tested, 85 B */
extern uint16_t stock_contrast_curve_b(uint8_t v); /* 0x264137 tested, 85 B */
extern uint32_t stock_offset_add_clamp_u16(uint32_t mode, uint32_t v, uint32_t lo, uint32_t hi, uint32_t off); /* 0x266b04 tested, 58 B */
extern uint16_t stock_value_to_percent_u8(uint16_t x, uint16_t lo, uint16_t hi); /* 0x266b72 tested, 67 B */
extern uint16_t stock_hue_osd_to_angle_deg(uint8_t v); /* 0x267670 tested, 56 B */
extern uint32_t stock_smart_hdr_path_enabled(void); /* 0x267838 tested, 112 B */
extern uint32_t stock_osd_get_transparency_percent(void); /* 0x268184 tested, 32 B */
extern uint16_t stock_backlight_out_to_level_q8(uint32_t x); /* 0x27ece2 tested, 32 B */
extern uint32_t stock_text_colour_for_state(uint16_t id, uint32_t state, uint32_t argb); /* 0x284d26 exercised */
extern uint32_t stock_u32_to_u16_decimal(uint32_t v, uint8_t *buf, uint32_t width); /* 0x2853dc tested, 79 B */
extern uint32_t stock_osd_main_menu_action_dispatcher(uint32_t action); /* 0x28df9b read-high */
extern void stock_main_menu_open(void); /* 0x290f46 read-medium */
extern void stock_text_record_load(uint16_t index, struct stock_osd_text_record *out); /* 0x295c80 exercised */
extern void stock_osd_draw_primitive(uint32_t kind, const void *record, struct stock_osd_draw_context *context, const struct stock_osd_rect *rect); /* 0x295da8 read-high */
extern uint32_t stock_osd_begin_paint(void); /* 0x29656d tested, 25 B */
extern uint32_t stock_osd_swap_buffers(uint32_t r3); /* 0x29659f tested, 22 B */
extern uint32_t * stock_osd_get_window_rect(uint32_t *out); /* 0x2965fc tested, 32 B */
extern void stock_osd_fill_surface_rect(const uint8_t *buffer, uint32_t argb, const struct stock_osd_rect *rect); /* 0x296d7e exercised */
extern uint32_t stock_zui_u16_to_string(uint32_t v); /* 0x2978f5 tested, 45 B */
extern uint8_t stock_osd_page_alpha(uint32_t osd_id); /* 0x297c10 read-medium, 61 B */
extern uint8_t stock_osd_page_blend_enable(uint32_t osd_id); /* 0x297c4d read-medium */
extern uint16_t stock_window_focus_get(void); /* 0x297e9c exercised */
extern uint32_t stock_page_state_build(void); /* 0x297ec2 exercised */
extern void stock_window_rect_get(uint16_t id, struct stock_osd_rect *out); /* 0x2981fb exercised */
extern uint32_t stock_zui_invalidate_window(uint32_t id); /* 0x2984e5 tested, 49 B */
extern uint32_t stock_window_move(uint16_t id, int16_t x, int16_t y); /* 0x298612 exercised */
extern uint32_t stock_window_focus_set(uint16_t id); /* 0x29878a exercised */
extern uint32_t stock_window_show(uint16_t id, uint8_t on); /* 0x298a93 exercised */
extern uint32_t stock_zui_state_text_win_proc(uint16_t id, const struct stock_zui_message *message); /* 0x299875 read-high */
extern uint32_t stock_flash_read(uint32_t flash_offset, void *destination, uint32_t length); /* 0x29e212 read-high, 39 B */
extern uint32_t stock_gfx_image_slot_free(uint32_t n); /* 0x2a279e tested, 34 B */
extern uint32_t stock_flash_read_wrapper(uint32_t flash_offset, uint32_t length, void *destination); /* 0x2a3b24 read-high */
extern uint32_t stock_ge_set_rotate(uint32_t v); /* 0x2a4ae4 tested, 27 B */
extern uint32_t stock_ge_set_option_0x11(uint32_t v); /* 0x2a4aff tested, 27 B */
extern uint32_t stock_ge_set_option_0x12(uint32_t v); /* 0x2a4b1a tested, 27 B */
extern uint32_t stock_ge_set_clip_window_corners(const uint16_t *a, const uint16_t *b); /* 0x2a5195 tested, 75 B */
extern uint32_t stock_gop_fb_record_address(uint32_t id); /* 0x2a8a7b tested, 54 B */
extern uint32_t stock_gop_gwin_id_valid(uint32_t id); /* 0x2a8d77 tested, 38 B */
extern void stock_delay_busy_us(uint32_t microseconds); /* 0x2b03a3 read-medium */
extern uint32_t stock_time_ms(void); /* 0x2b054c read-high */
extern void stock_task_delay_ms(uint32_t milliseconds); /* 0x2b056b read-high */
extern uint32_t stock_riu_read8_direct(uint32_t reg); /* 0x2b13ed tested, 67 B */
extern void stock_riu_write8_direct(uint32_t reg, uint32_t val); /* 0x2b1430 tested, 64 B */
extern uint32_t stock_riu_read16_direct(uint32_t reg); /* 0x2b1470 tested, 49 B */
extern void stock_riu_write8_masked_direct(uint32_t reg, uint32_t val, uint32_t mask); /* 0x2b14cc tested, 60 B */
extern void stock_riu_write16_masked_direct(uint32_t reg, uint32_t val, uint32_t mask); /* 0x2b1508 tested, 58 B */
extern uint32_t stock_menuload_bank_code(uint32_t r); /* 0x2b158e tested, 68 B */
extern uint32_t stock_menuload_get_trigger_bit(void); /* 0x2b1826 tested, 29 B */
extern uint16_t * stock_glyph_clear_buffer(uint16_t *p); /* 0x2b1ca4 tested, 18 B */
extern uint32_t stock_colour_set_matrix_3c(uint32_t w, uint32_t m); /* 0x2b3054 tested, 21 B */
extern uint32_t stock_colour_set_matrix_34(uint32_t w, uint32_t m); /* 0x2b311d tested, 21 B */
extern short stock_cos_degrees_q10(int deg); /* 0x2b408f tested, 71 B */
extern short stock_sin_degrees_q10(int deg); /* 0x2b40d6 tested, 71 B */
extern int stock_classify_primary_by_xy(float x, float y); /* 0x2b4261 tested, 142 B */
extern unsigned char stock_primaries_all_nonzero(const float *p); /* 0x2b42ef tested, 229 B */
extern void stock_set_luminance_from_ten_thousandths(int v); /* 0x2b45b5 tested, 44 B */
extern float * stock_mat3x3_mul_float(float *out, const float *a, const float *b); /* 0x2b4ab7 tested, 249 B */
extern uint32_t stock_set_flag_473675(void); /* 0x2b4d1c tested, 14 B */
extern uint32_t * stock_zero_32_bytes(uint32_t *p); /* 0x2b515b tested, 26 B */
extern uint32_t stock_pq_eotf_code16(uint32_t code); /* 0x2b66f5 read-high */
extern uint32_t stock_pow_q16_1to2(uint32_t x, uint32_t p); /* 0x2b6893 tested, 132 B */
extern uint32_t stock_oetf_power_linear_q16(uint32_t x, uint32_t g, uint32_t c, uint32_t knee, uint32_t slope, uint32_t f, uint8_t flag); /* 0x2b6941 tested, 160 B */
extern uint32_t stock_pq_code10_from_nits(uint32_t nits, uint32_t unit); /* 0x2b6c1b read-high */
extern uint32_t stock_pack_minifloat_e5m14(uint32_t x); /* 0x2b7568 tested, 33 B */
extern int stock_matrix3x3_to_s1_14(const float *m, short *out); /* 0x2b7589 tested, 192 B */
extern uint32_t stock_window0_width_aligned4(void); /* 0x2b7649 tested, 19 B */
extern uint32_t stock_sum_u32_range(const uint32_t *a, uint16_t lo, uint16_t hi); /* 0x2ccb6a tested, 30 B */
extern void stock_curve_sample_18_points(const uint16_t *in, int *out); /* 0x2ccc12 tested, 120 B */
extern void stock_curve_rescale_256(uint32_t *a, uint32_t hi, uint32_t lo, uint32_t div); /* 0x2cccad tested, 36 B */
extern uint32_t stock_ld_temporal_strength(uint32_t k, uint32_t lo, uint32_t hi, uint32_t x); /* 0x2dbb9d tested, 34 B */
extern void stock_ld_apply_curve(uint16_t *zones, const uint8_t *curve); /* 0x2dbc01 exercised, 129 B */
extern void stock_ld_read_statistics(uint16_t *pack); /* 0x2dc412 exercised, 593 B */
extern void stock_ld_spatial_filter(const uint16_t *in_zones, uint16_t *out_zones); /* 0x2dc663 exercised, 2061 B */
extern void stock_ld_temporal_filter(const uint16_t *zones, uint16_t *previous); /* 0x2dce70 exercised, 466 B */
extern void stock_ld_downscale(uint16_t *pack, uint16_t *zones); /* 0x2dd042 exercised, 1205 B */
extern void stock_ld_global_strength(uint16_t *led); /* 0x2dd56c exercised, 136 B */
extern void stock_ld_dimming_strength(uint16_t *zones); /* 0x2dd5f4 exercised, 134 B */
extern void stock_ld_overrides_and_split(const uint16_t *zones, uint16_t *led, uint8_t *bytes); /* 0x2dd67a exercised, 1158 B */
extern uint32_t stock_irq_register_handler(uint32_t n, uint32_t handler); /* 0x2deea7 tested, 25 B */
extern uint32_t stock_in_interrupt_context(void); /* 0x2def89 tested, 29 B */
extern void stock_dcache_flush(void *address, uint32_t length); /* 0x2df09c read-high */
extern void * stock_memset(void *dst, int c, uint32_t n); /* 0x2df938 tested, 21 B */
extern void stock_assert_fail(const char *file, uint32_t line) __attribute__((noreturn)); /* 0x2df974 read-high, 31 B */
extern uint32_t stock_soft_timer_set_period(uint32_t period, uint32_t id); /* 0x2e3016 tested, 24 B */
extern void * stock_heap_alloc(uint32_t bytes); /* 0x2e36a0 exercised */
extern int stock_memcmp(const void *a, const void *b, uint32_t n); /* 0x2e46bc tested, 72 B */
extern void * stock_memcpy(void *dst, const void *src, uint32_t n); /* 0x2e4704 tested, 89 B */
extern char * stock_strcpy(char *dst, const char *src); /* 0x2e475d tested, 81 B */
extern uint32_t stock_strlen(const char *s); /* 0x2e47ae tested, 64 B */

/* ---- address only ---- */
extern char stock_pipe_output_window_regs_reapply[]; /* 0x208000 name-medium, 73 B */
extern char stock_byte_in_list_2e8808[]; /* 0x208049 name-medium, 37 B */
extern char stock_xor_checksum8[]; /* 0x20806e name-low, 26 B */
extern char stock_buffer_is_blank[]; /* 0x208088 name-low, 56 B */
extern char stock_lut_record_load_default[]; /* 0x2080c0 name-medium, 125 B */
extern char stock_lut_record_set_byte[]; /* 0x20813d name-medium, 36 B */
extern char stock_lut_record_eeprom_offset[]; /* 0x208161 name-medium, 22 B */
extern char stock_matrix_record_eeprom_offset[]; /* 0x208177 name-medium, 25 B */
extern char stock_matrix_record_set_coeff[]; /* 0x2081eb name-medium, 31 B */
extern char stock_backlight_curve_eeprom_offset[]; /* 0x20820a name-medium, 17 B */
extern char stock_backlight_curve_save_to_eeprom[]; /* 0x20821b name-low, 100 B */
extern char stock_matrix_record_save[]; /* 0x20827f name-medium, 110 B */
extern char stock_factory_lut_record_write[]; /* 0x2082ed name-medium, 78 B */
extern char stock_factory_colour_record_save[]; /* 0x20833b name-medium, 66 B */
extern char stock_final_table_channels_load[]; /* 0x208441 name-low, 70 B */
extern char stock_matrix_record_load_by_id[]; /* 0x208487 name-low, 162 B */
extern char stock_window_colour_luts_enable_set[]; /* 0x208529 name-none, 86 B */
extern char stock_colour_space_cal_load[]; /* 0x20857f name-low, 507 B */
extern char stock_window_solid_colour_set[]; /* 0x2088ad name-low, 372 B */
extern char stock_frame_colour_force[]; /* 0x208a21 name-low, 446 B */
extern char stock_factory_colour_upload_commands[]; /* 0x208bdf name-low, 799 B */
extern char stock_input_rgb_to_ycc_coef_get[]; /* 0x208f2d name-low, 182 B */
extern char stock_dlc_luma_curve_write[]; /* 0x208fe3 name-low, 203 B */
extern char stock_test_pattern_set_colour[]; /* 0x2090ae name-low, 290 B */
extern char stock_color_hue_enable[]; /* 0x2092a1 name-low, 171 B */
extern char stock_color_axis_third_set[]; /* 0x20934c name-low, 151 B */
extern char stock_color_third_value_enable[]; /* 0x2093e3 name-low, 183 B */
extern char stock_window_input_range_stage_set[]; /* 0x20949a name-low, 203 B */
extern char stock_window_tone_lut_enable_hw[]; /* 0x209565 name-low, 164 B */
extern char stock_window_pipes_flag_1a10_set[]; /* 0x209609 name-low, 160 B */
extern char stock_dlc_histogram_arm[]; /* 0x2096a9 name-low, 173 B */
extern char stock_window_yuv_path_blocks_set[]; /* 0x209756 name-medium, 447 B */
extern char stock_rgb_offset_enable[]; /* 0x209915 name-low, 162 B */
extern char stock_window_peaking_write[]; /* 0x2099b7 name-low, 254 B */
extern char stock_color_saturation_enable[]; /* 0x209ab5 name-low, 270 B */
extern char stock_histogram_window_size_set[]; /* 0x209bc3 name-low, 271 B */
extern char stock_degamma_sram_channel_write_256[]; /* 0x209cd2 name-medium, 303 B */
extern char stock_window_size_to_bk1b_set[]; /* 0x209e01 name-low, 231 B */
extern char stock_window_gamma_lut_enable_hw[]; /* 0x209f8b name-low, 190 B */
extern char stock_window_degamma_lut_enable_hw[]; /* 0x20a049 name-low, 190 B */
extern char stock_window_tables_enable[]; /* 0x20a107 name-low, 251 B */
extern char stock_post_lut_enable[]; /* 0x20a202 name-low, 167 B */
extern char stock_color_saturation_set[]; /* 0x20a2a9 name-medium, 315 B */
extern char stock_write_gamma_lut_12bit[]; /* 0x20a3e4 name-medium, 297 B */
extern char stock_write_gamma_lut_preset[]; /* 0x20a50d name-low, 294 B */
extern char stock_window_degamma_load_channel_raw[]; /* 0x20a633 name-low, 299 B */
extern char stock_luma_histogram_read[]; /* 0x20a75e name-medium, 611 B */
extern char stock_input_csc_program[]; /* 0x20aa43 name-low, 590 B */
extern char stock_write_post_lut[]; /* 0x20ac91 name-low, 276 B */
extern char stock_post_lut_load[]; /* 0x20ada5 name-low, 177 B */
extern char stock_window_table10_load_channel[]; /* 0x20ae56 name-low, 457 B */
extern char stock_window_packed_lut_load_channel[]; /* 0x20b106 name-medium, 644 B */
extern char stock_window_packed_lut_load[]; /* 0x20b38a name-medium, 231 B */
extern char stock_test_pattern_full_screen[]; /* 0x20b471 name-medium, 258 B */
extern char stock_test_pattern_window[]; /* 0x20b573 name-low, 402 B */
extern char stock_cal_slot_base_eeprom_offset[]; /* 0x20b705 name-medium, 19 B */
extern char stock_cal_slot_grid_eeprom_offset[]; /* 0x20b718 name-low, 20 B */
extern char stock_cal_slot_grid_invalidate[]; /* 0x20b77b name-medium, 30 B */
extern char stock_cal_slot_summary_write[]; /* 0x20b799 name-low, 69 B */
extern char stock_cal_slot_lut_record_save[]; /* 0x20b7de name-medium, 81 B */
extern char stock_cal_slot_summary_read[]; /* 0x20b82f name-low, 69 B */
extern char stock_cal_slot_summaries_load[]; /* 0x20b874 name-medium, 50 B */
extern char stock_cal_slot_erase[]; /* 0x20b8a6 name-medium, 120 B */
extern char stock_cal_slots_erase_all[]; /* 0x20b91e name-low, 120 B */
extern char stock_uniformity_grid_pack_and_flatten[]; /* 0x20ba0c name-medium, 147 B */
extern char stock_apply_calibration_record[]; /* 0x20ba9f name-low, 1268 B */
extern char stock_cal_slot_load_and_apply[]; /* 0x20bf93 name-medium, 299 B */
extern char stock_dell_cal_subcode_dispatch[]; /* 0x20c0be name-low, 5718 B */
extern char stock_audio_mute_state_clear[]; /* 0x20d714 name-medium, 36 B */
extern char stock_audio_input_code_get[]; /* 0x20d738 name-medium, 26 B */
extern char stock_audio_mute_reason_b_update[]; /* 0x20d979 name-medium, 446 B */
extern char stock_audio_volume_restore[]; /* 0x20db37 name-medium, 445 B */
extern char stock_audio_volume_mute[]; /* 0x20dcf4 name-medium, 394 B */
extern char stock_audio_volume_apply_mute[]; /* 0x20de7e name-medium, 11 B */
extern char stock_audio_mute_reason_update[]; /* 0x20de89 name-medium, 377 B */
extern char stock_audio_input_select[]; /* 0x20e016 name-medium, 110 B */
extern char stock_output_stage_phy_trim_write[]; /* 0x20e084 name-none, 541 B */
extern char stock_audio_112d00_enable[]; /* 0x20e3a8 name-medium, 74 B */
extern char stock_audio_route_for_source[]; /* 0x20e748 name-medium, 341 B */
extern char stock_audio_output_mode_apply[]; /* 0x20e9bf name-medium, 1061 B */
extern char stock_bank_112b_112d_init[]; /* 0x20ede4 name-low, 1498 B */
extern char stock_audio_block_init[]; /* 0x20f3be name-medium, 24 B */
extern char stock_audio_route_code_compute[]; /* 0x20f3d6 name-medium, 252 B */
extern char stock_audio_route_update[]; /* 0x20f4d2 name-medium, 100 B */
extern char stock_audio_route_poll[]; /* 0x20f536 name-medium, 44 B */
extern char stock_audio_coef_table_load[]; /* 0x20f562 name-medium, 226 B */
extern char stock_audio_init[]; /* 0x20f644 name-medium, 38 B */
extern char stock_source_index_by_port_id[]; /* 0x20f66a name-low, 53 B */
extern char stock_ddc_port_reg16_get[]; /* 0x20f69f name-low, 91 B */
extern char stock_ddc_port_reg_offset[]; /* 0x20f6fa name-medium, 33 B */
extern char stock_ddc_port_ctrl_set_bit3[]; /* 0x20f71b name-low, 111 B */
extern char stock_ddc_port_ctrl_set_bits45[]; /* 0x20f78a name-low, 111 B */
extern char stock_ddc_port_bit6_get[]; /* 0x20f7f9 name-low, 91 B */
extern char stock_ddc_port_bit7_get[]; /* 0x20f854 name-low, 95 B */
extern char stock_ddc_port_event_bit_get[]; /* 0x20f8b3 name-low, 97 B */
extern char stock_ddc_port_flags_set[]; /* 0x20f914 name-low, 111 B */
extern char stock_ddc_port_tx_byte_write[]; /* 0x20f983 name-low, 71 B */
extern char stock_ddc_port_status_get[]; /* 0x20fa39 name-low, 91 B */
extern char stock_ddc_port_data_get[]; /* 0x20fa94 name-low, 91 B */
extern char stock_ddc_rx_state_clear[]; /* 0x20faef name-medium, 70 B */
extern char stock_ddc_port_flags_clear[]; /* 0x20fb35 name-medium, 29 B */
extern char stock_ddc_reply_checksum_xor[]; /* 0x20fb52 name-low, 55 B */
extern char stock_ddc_slave_port_service[]; /* 0x20fb89 name-low, 2060 B */
extern char stock_ddc_wait_state6_clear[]; /* 0x210429 name-medium, 78 B */
extern char stock_ddc_reply_checksum_and_transmit[]; /* 0x210477 name-low, 362 B */
extern char stock_ddc_ci_request_complete_handler[]; /* 0x2105e1 name-low, 246 B */
extern char stock_mainloop_deferred_actions[]; /* 0x2106d7 name-medium, 1587 B */
extern char stock_ddc_slave_init[]; /* 0x210d0a name-low, 992 B */
extern char stock_indirect_bus_write_u16[]; /* 0x21124c name-medium, 86 B */
extern char stock_indirect_bus_write_u32_4ffc[]; /* 0x2112a2 name-medium, 68 B */
extern char stock_indirect_bus_read_u16[]; /* 0x2112e6 name-medium, 82 B */
extern char stock_port_id_to_bit[]; /* 0x211429 name-low, 62 B */
extern char stock_port_flags_to_port_kind[]; /* 0x211467 name-low, 82 B */
extern char stock_port_class_masks_any[]; /* 0x2114b9 name-medium, 31 B */
extern char stock_port_kind_minus_one_mod8[]; /* 0x2114d8 name-low, 54 B */
extern char stock_dp_port_link_trained[]; /* 0x211749 name-low, 56 B */
extern char stock_source_freesync_active[]; /* 0x211873 name-low, 112 B */
extern char stock_dp_only_call_0x20fdef[]; /* 0x2118e3 name-low, 56 B */
extern char stock_dp_only_call_0x20f98f[]; /* 0x21191b name-low, 56 B */
extern char stock_dp_port_get_u16_pair[]; /* 0x21198b name-low, 74 B */
extern char stock_port_phy_blocks_init[]; /* 0x2119d5 name-medium, 183 B */
extern char stock_port_signal_ready_by_class[]; /* 0x211b90 name-medium, 43 B */
extern char stock_port_capability_by_class[]; /* 0x211dbc name-medium, 129 B */
extern char stock_port_signal_class_get[]; /* 0x211e3d name-medium, 142 B */
extern char stock_hdmi_packet_get[]; /* 0x211ecb name-medium, 246 B */
extern char stock_port_info_build[]; /* 0x21201a name-low, 118 B */
extern char stock_port_register_and_activate[]; /* 0x2120e4 name-medium, 450 B */
extern char stock_port_route_hdmi[]; /* 0x21266d name-medium, 64 B */
extern char stock_port_route_alt[]; /* 0x2126ad name-medium, 56 B */
extern char stock_input_port_switch[]; /* 0x2126e5 name-medium, 129 B */
extern char stock_hdmi_port_status_clear_bit17_only[]; /* 0x212766 name-low, 17 B */
extern char stock_input_poll_tick[]; /* 0x212882 name-medium, 69 B */
extern char stock_edid_table_select_and_load[]; /* 0x212a58 name-medium, 143 B */
extern char stock_port_index_clamp[]; /* 0x212bce name-low, 36 B */
extern char stock_port_stub_zero[]; /* 0x212c20 name-medium, 20 B */
extern char stock_input_id_to_port_index[]; /* 0x212da5 name-low, 28 B */
extern char stock_dp_vsc_colorimetry_map[]; /* 0x212dc1 name-medium, 220 B */
extern char stock_port_record_byte37_get[]; /* 0x212f09 name-low, 35 B */
extern char stock_port_record_byte39_get[]; /* 0x212f2c name-low, 35 B */
extern char stock_port_record_byte3a_get[]; /* 0x212f4f name-low, 35 B */
extern char stock_port_record_packet_ff_get[]; /* 0x212f98 name-medium, 52 B */
extern char stock_port_timing_is_interlaced_like[]; /* 0x213037 name-low, 115 B */
extern char stock_port_record_mode_is_4_or_5[]; /* 0x2130aa name-low, 49 B */
extern char stock_port_record_mode_is_5[]; /* 0x2130db name-low, 44 B */
extern char stock_dp_port_msa_timing_capture[]; /* 0x2132be name-medium, 266 B */
extern char stock_dp_port_dpcd_revision_select[]; /* 0x213541 name-medium, 24 B */
extern char stock_port_wait_counter_change[]; /* 0x213579 name-medium, 118 B */
extern char stock_port_hdmi_rx_enable[]; /* 0x213623 name-medium, 104 B */
extern char stock_dprx_init_ports[]; /* 0x213772 name-medium, 264 B */
extern char stock_port_status_read_and_notify[]; /* 0x213a34 name-low, 113 B */
extern char stock_dprx_colour_format_decode[]; /* 0x213aa9 name-medium, 607 B */
extern char stock_hdmi_port_reg11c2_bit0_by_input[]; /* 0x213d60 name-low, 16 B */
extern char stock_dp_sink_sleep_watch[]; /* 0x213d70 name-medium, 516 B */
extern char stock_port_timing_capture_all[]; /* 0x21400c name-medium, 83 B */
extern char stock_panel_dp_tx_port2_init[]; /* 0x214071 name-medium, 22 B */
extern char stock_panel_dp_wait_hpd_and_train[]; /* 0x214087 name-medium, 102 B */
extern char stock_mode_const_selector_200_400_600_b[]; /* 0x214109 name-medium, 31 B */
extern char stock_mode_const_selector_800_b00_300[]; /* 0x214147 name-medium, 31 B */
extern char stock_mode_const_selector_200_400_600_a[]; /* 0x214166 name-medium, 31 B */
extern char stock_port_reg_offset_180f[]; /* 0x214185 name-medium, 31 B */
extern char stock_bit_reverse_u8[]; /* 0x2141a4 name-low, 32 B */
extern char stock_port_pixel_mode_class[]; /* 0x214295 name-low, 16 B */
extern char stock_dprx_11c5_bit7_set[]; /* 0x2142f3 name-medium, 20 B */
extern char stock_dprx_1103_bit6_set[]; /* 0x214339 name-medium, 36 B */
extern char stock_dprx_c4_bit6_from_mask[]; /* 0x21435d name-medium, 131 B */
extern char stock_dprx_ports_enable[]; /* 0x2143e0 name-medium, 113 B */
extern char stock_dprx_163f68_port_bit[]; /* 0x214451 name-medium, 41 B */
extern char stock_port_phy_bit7_set[]; /* 0x21451f name-medium, 94 B */
extern char stock_hdmi_port_bit3_assign[]; /* 0x21463b name-medium, 42 B */
extern char stock_hdmi_audio_clock_set[]; /* 0x214665 name-medium, 252 B */
extern char stock_hdmi_rx_reset_status[]; /* 0x214761 name-medium, 94 B */
extern char stock_edid_port_bit7_set[]; /* 0x214caf name-medium, 124 B */
extern char stock_edid_port_bit5_set[]; /* 0x214d2b name-low, 124 B */
extern char stock_dprx_dpcd_write[]; /* 0x214f2e name-medium, 126 B */
extern char stock_dprx_sink_id_write[]; /* 0x214fac name-medium, 132 B */
extern char stock_dprx_capability_set[]; /* 0x215030 name-medium, 316 B */
extern char stock_dprx_packet_spd_read[]; /* 0x215470 name-medium, 127 B */
extern char stock_dprx_vsc_db16_18_read[]; /* 0x21552a name-medium, 124 B */
extern char stock_dprx_msa_misc_read[]; /* 0x2155a6 name-medium, 61 B */
extern char stock_dprx_audio_channels_read[]; /* 0x2155e3 name-medium, 104 B */
extern char stock_dprx_packet_hdr_read[]; /* 0x21564b name-medium, 153 B */
extern char stock_dprx_161d19_bit4_get[]; /* 0x21574a name-medium, 30 B */
extern char stock_dp_rx_timing_ignore_bit[]; /* 0x215768 name-medium, 35 B */
extern char stock_dprx_link_rate_get[]; /* 0x2157bf name-medium, 40 B */
extern char stock_hdmi_port_event_test_clear[]; /* 0x215992 name-medium, 67 B */
extern char stock_hdmi_rx_clock_ratio40_get[]; /* 0x215a2e name-medium, 34 B */
extern char stock_hdmi_avi_pixel_repetition_get[]; /* 0x215a50 name-medium, 95 B */
extern char stock_hdmi_gcp_color_depth_get[]; /* 0x215aaf name-medium, 91 B */
extern char stock_hdmi_avi_itc_get[]; /* 0x215b70 name-medium, 40 B */
extern char stock_hdmi_avi_colorimetry_decode[]; /* 0x215b98 name-low, 333 B */
extern char stock_hdmi_status_clock_big_change_take[]; /* 0x215ce5 name-medium, 101 B */
extern char stock_hdmi_status_bit2_take[]; /* 0x215d4a name-medium, 72 B */
extern char stock_hdmi_status_no_input_clock_take[]; /* 0x215d92 name-medium, 72 B */
extern char stock_hdmi_de_stable_check[]; /* 0x215e5e name-medium, 63 B */
extern char stock_hdmi_status_173008_take[]; /* 0x215e9d name-medium, 56 B */
extern char stock_hdmi_status_bit7_take[]; /* 0x215ef1 name-medium, 85 B */
extern char stock_edid_sram_byte_write[]; /* 0x2161dd name-medium, 70 B */
extern char stock_dprx_port_events_init[]; /* 0x216562 name-medium, 86 B */
extern char stock_dprx_reg_2702_read[]; /* 0x2165b8 name-medium, 27 B */
extern char stock_dp_msa_field_read[]; /* 0x2165d3 name-medium, 116 B */
extern char stock_dp_audio_sample_rate_code[]; /* 0x216647 name-medium, 441 B */
extern char stock_dp_stream_pixel_clock_get[]; /* 0x216800 name-medium, 170 B */
extern char stock_dp_lanes_trained[]; /* 0x2168aa name-medium, 123 B */
extern char stock_dp_edid_sram_write[]; /* 0x216925 name-medium, 409 B */
extern char stock_edid_port_load[]; /* 0x216abe name-medium, 488 B */
extern char stock_hdmi_port_timing_read[]; /* 0x216ca6 name-medium, 145 B */
extern char stock_hdmi_port_pair_match_check[]; /* 0x216daf name-medium, 207 B */
extern char stock_hdmi_port_status_173002_read[]; /* 0x216e7e name-medium, 28 B */
extern char stock_hdmi_port_events_take[]; /* 0x217026 name-medium, 169 B */
extern char stock_hdmi_port_status_clear[]; /* 0x2170cf name-low, 761 B */
extern char stock_hdmi_rx_common_init[]; /* 0x2173c8 name-medium, 214 B */
extern char stock_dprx_ad_bit4_set[]; /* 0x21755e name-medium, 92 B */
extern char stock_rx_input_mux_select[]; /* 0x2175ba name-medium, 397 B */
extern char stock_dprx_port_phy_init[]; /* 0x217747 name-medium, 293 B */
extern char stock_dprx_analog_trim_apply[]; /* 0x21786c name-medium, 339 B */
extern char stock_hdmi_phy_rate_class_apply[]; /* 0x217ddd name-medium, 541 B */
extern char stock_hdmi_clock_stable_event_take[]; /* 0x21807c name-medium, 67 B */
extern char stock_hdmi_tmds_clock_measure[]; /* 0x2180d8 name-medium, 110 B */
extern char stock_hdmi_audio_sample_rate_khz[]; /* 0x218146 name-medium, 339 B */
extern char stock_hdmi_rx_port_pair_route[]; /* 0x218299 name-low, 1257 B */
extern char stock_hdmi_rx_port_enable[]; /* 0x218782 name-medium, 193 B */
extern char stock_hdmi_phy_lane_codes_set[]; /* 0x218921 name-medium, 80 B */
extern char stock_hdmi_phy_mode_set[]; /* 0x218971 name-medium, 182 B */
extern char stock_hdmi_phy_set_rate_bits[]; /* 0x218aef name-medium, 381 B */
extern char stock_hdmi_phy_eq_set_load[]; /* 0x218c6c name-medium, 602 B */
extern char stock_hdmi_scdc_reg_write[]; /* 0x218ec6 name-medium, 136 B */
extern char stock_hdmi_scdc_clear[]; /* 0x218f4e name-low, 114 B */
extern char stock_hdmi_port_hpd_enable_set[]; /* 0x218fc0 name-medium, 370 B */
extern char stock_hdmi_phy_lock_state_machine[]; /* 0x2191f9 name-medium, 477 B */
extern char stock_hdmi_rx_event_block_init[]; /* 0x2193d6 name-medium, 256 B */
extern char stock_hdmi_rx_event_collect_ack[]; /* 0x219577 name-medium, 614 B */
extern char stock_hdmi_rx_phy_init_all_ports[]; /* 0x2197dd name-medium, 332 B */
extern char stock_hdmi_rx_port_regs_program[]; /* 0x219929 name-none, 2726 B */
extern char stock_hdmi_phy_recovery_step[]; /* 0x21a3d3 name-medium, 305 B */
extern char stock_hdmi_phy_rate_tracking_step[]; /* 0x21a504 name-low, 345 B */
extern char stock_hdmi_receiver_reenable[]; /* 0x21a65d name-medium, 222 B */
extern char stock_hdmi_port_error_reset[]; /* 0x21a73b name-medium, 35 B */
extern char stock_hdmi_packet_content_read[]; /* 0x21abc8 name-low, 1166 B */
extern char stock_hdmi_freesync_spd_apply[]; /* 0x21b056 name-medium, 155 B */
extern char stock_hdmi_port_signal_reset[]; /* 0x21b0f1 name-low, 113 B */
extern char stock_hdmi_rx_port_init[]; /* 0x21b1cd name-low, 1915 B */
extern char stock_panel_dp_tx_open[]; /* 0x21b9d1 name-medium, 51 B */
extern char stock_panel_dp_hpd_event_pending[]; /* 0x21ba33 name-medium, 74 B */
extern char stock_panel_dp_hpd_level[]; /* 0x21ba7d name-low, 48 B */
extern char stock_dp_tx_set_drive_param_a[]; /* 0x21baad name-medium, 42 B */
extern char stock_panel_dp_tx_set_link_levels[]; /* 0x21bb55 name-medium, 158 B */
extern char stock_dp_tx_port_map_dispatch[]; /* 0x21bbf3 name-medium, 41 B */
extern char stock_panel_dp_aux_write[]; /* 0x21bc78 name-low, 312 B */
extern char stock_panel_dp_aux_transaction_noreply[]; /* 0x21bdb0 name-medium, 221 B */
extern char stock_panel_dp_aux_read[]; /* 0x21be8d name-low, 329 B */
extern char stock_panel_dp_link_training[]; /* 0x21bfd6 name-medium, 1581 B */
extern char stock_panel_dp_link_status_ok[]; /* 0x21c603 name-medium, 68 B */
extern char stock_panel_dp_irq_service[]; /* 0x21c647 name-medium, 191 B */
extern char stock_panel_dp_irq_service_alt[]; /* 0x21c706 name-medium, 183 B */
extern char stock_panel_dp_irq_dispatch[]; /* 0x21c7bd name-medium, 30 B */
extern char stock_dp_tx_main_link_init[]; /* 0x21c7db name-medium, 64 B */
extern char stock_panel_dp_tx_port_init[]; /* 0x21c81b name-medium, 114 B */
extern char stock_panel_dp_tx_init[]; /* 0x21c88d name-medium, 66 B */
extern char stock_panel_dptx_pattern_regs_fill[]; /* 0x21ca03 name-medium, 127 B */
extern char stock_panel_dp_tx_hbr3_tune[]; /* 0x21cb20 name-medium, 104 B */
extern char stock_panel_dp_hpd_irq_reset[]; /* 0x21cb88 name-medium, 160 B */
extern char stock_dp_tx_all_reset_pulse[]; /* 0x21cc28 name-medium, 390 B */
extern char stock_dp_tx_reg_bit2_assign[]; /* 0x21cdae name-medium, 39 B */
extern char stock_dp_tx_set_lane_count[]; /* 0x21cddb name-medium, 71 B */
extern char stock_dp_tx_set_bit_113000_4[]; /* 0x21ce22 name-medium, 42 B */
extern char stock_dp_tx_clear_bit_11301d_3[]; /* 0x21ce7d name-medium, 24 B */
extern char stock_panel_dptx_block_1130_init[]; /* 0x21ce95 name-medium, 284 B */
extern char stock_dp_tx_set_11301a_fields[]; /* 0x21cfb1 name-medium, 62 B */
extern char stock_panel_dptx_rate_synth_nominal[]; /* 0x21cfef name-medium, 331 B */
extern char stock_panel_dptx_rate_synth_ssc[]; /* 0x21d13a name-medium, 421 B */
extern char stock_panel_dptx_rate_divider_set[]; /* 0x21d2df name-medium, 353 B */
extern char stock_panel_dp_tx_trim_read[]; /* 0x21d4d0 name-medium, 364 B */
extern char stock_dp_aux_tx_status_bit6[]; /* 0x21d674 name-medium, 33 B */
extern char stock_panel_dp_aux_reply_status_read[]; /* 0x21d6ce name-medium, 30 B */
extern char stock_dp_aux_tx_trim_read[]; /* 0x21d728 name-medium, 104 B */
extern char stock_panel_dp_status_read_port[]; /* 0x21d790 name-medium, 76 B */
extern char stock_panel_dptx_hpd_raw[]; /* 0x21d7dc name-medium, 60 B */
extern char stock_panel_dp_status_read[]; /* 0x21d818 name-low, 74 B */
extern char stock_panel_dp_tx_training_pattern_set[]; /* 0x21db7c name-medium, 286 B */
extern char stock_dp_aux_tx_start_write[]; /* 0x21dd7f name-medium, 70 B */
extern char stock_dp_aux_tx_push_byte[]; /* 0x21ddc5 name-medium, 20 B */
extern char stock_dp_aux_tx_set_write_request[]; /* 0x21ddd9 name-medium, 111 B */
extern char stock_dp_aux_tx_write_one_byte[]; /* 0x21de48 name-low, 198 B */
extern char stock_dp_aux_tx_fifo_clear[]; /* 0x21df30 name-medium, 17 B */
extern char stock_dp_aux_tx_clear_status[]; /* 0x21dfee name-medium, 18 B */
extern char stock_dp_aux_tx_hw_init[]; /* 0x21e000 name-medium, 264 B */
extern char stock_panel_dp_tx_bank1106_init[]; /* 0x21e108 name-medium, 153 B */
extern char stock_dp_tx_port_block_111a_init[]; /* 0x21e1a1 name-medium, 389 B */
extern char stock_dp_aux_tx_reset_fields[]; /* 0x21e36b name-medium, 100 B */
extern char stock_panel_dp_irq_ack_a[]; /* 0x21e40e name-medium, 125 B */
extern char stock_panel_dp_irq_ack_b[]; /* 0x21e48b name-medium, 122 B */
extern char stock_panel_output_phy_block_init[]; /* 0x21e5fe name-medium, 571 B */
extern char stock_overdrive_table_reg_setup[]; /* 0x21e839 name-medium, 102 B */
extern char stock_overdrive_enable[]; /* 0x21e89f name-low, 81 B */
extern char stock_overdrive_init[]; /* 0x21eabc name-low, 325 B */
extern char stock_window_pipe_source_register_base[]; /* 0x21eca4 name-low, 131 B */
extern char stock_port_type_reg_130x04_write[]; /* 0x21ed27 name-medium, 133 B */
extern char stock_port_capture_event_mask_set[]; /* 0x21ee05 name-medium, 96 B */
extern char stock_capture_reg16_bit1_set[]; /* 0x21ee9a name-low, 54 B */
extern char stock_capture_reg16_bit0_set[]; /* 0x21eed0 name-low, 75 B */
extern char stock_pipe_input_vfactor_bits_apply[]; /* 0x21ef1b name-low, 156 B */
extern char stock_pipe_reg1e_mode_set[]; /* 0x21efb7 name-low, 108 B */
extern char stock_pipe_reg15_bits43_set[]; /* 0x21f023 name-low, 69 B */
extern char stock_pipe_mask_set_reg90_bits12[]; /* 0x21f068 name-medium, 97 B */
extern char stock_pipe_source_select_set[]; /* 0x21f0f9 name-medium, 90 B */
extern char stock_pipe_route_port_to_pipe[]; /* 0x21f153 name-medium, 150 B */
extern char stock_output_pll_bits76_set[]; /* 0x21f1e9 name-medium, 119 B */
extern char stock_boot_chiptop_clock_bits_init[]; /* 0x21f260 name-medium, 1938 B */
extern char stock_output_clock_bit_122266_3[]; /* 0x21f9f2 name-medium, 28 B */
extern char stock_boot_chip_register_init_two_variants[]; /* 0x21fa0e name-low, 2607 B */
extern char stock_pipe_input_status_bit6_read[]; /* 0x22047d name-medium, 34 B */
extern char stock_pipe_input_fine_period_flag[]; /* 0x2204bc name-low, 89 B */
extern char stock_pipe_input_reg04_get[]; /* 0x220515 name-medium, 28 B */
extern char stock_pipe_source_select_get[]; /* 0x220531 name-low, 113 B */
extern char stock_pipe_reg_1c_read_14bit[]; /* 0x2205a2 name-low, 62 B */
extern char stock_pipes_event_status_mask_get[]; /* 0x22061e name-medium, 91 B */
extern char stock_capture_read_reg_0c[]; /* 0x220679 name-medium, 35 B */
extern char stock_capture_reg_2a_read_adjusted[]; /* 0x220727 name-low, 78 B */
extern char stock_capture_total_area_minus_1[]; /* 0x220792 name-low, 122 B */
extern char stock_panel_spread_spectrum_set[]; /* 0x22080c name-medium, 382 B */
extern char stock_aux_pll_ssc_set[]; /* 0x22098a name-medium, 374 B */
extern char stock_aux_pll_init[]; /* 0x220b00 name-medium, 162 B */
extern char stock_pipe_mask_set_reg90_bit3[]; /* 0x220c5c name-low, 116 B */
extern char stock_pipe_mask_set_reg90_bit0[]; /* 0x220cd0 name-low, 92 B */
extern char stock_pipe_mask_set_reg05_bit2[]; /* 0x220d89 name-low, 90 B */
extern char stock_capture_rect_reg_1c[]; /* 0x220e93 name-medium, 50 B */
extern char stock_capture_reg1e_set[]; /* 0x220ec5 name-low, 50 B */
extern char stock_capture_reg18_set[]; /* 0x220ef7 name-low, 50 B */
extern char stock_capture_reg1a_set[]; /* 0x220f29 name-low, 50 B */
extern char stock_pipe_capture_events_clear[]; /* 0x220f93 name-medium, 84 B */
extern char stock_output_stage_block_switch[]; /* 0x221417 name-medium, 130 B */
extern char stock_output_phy_clock_mode_set[]; /* 0x221499 name-none, 655 B */
extern char stock_input_port_frontend_config[]; /* 0x2217e2 name-medium, 711 B */
extern char stock_input_blocks_init[]; /* 0x221aa9 name-medium, 181 B */
extern char stock_capture_active_width[]; /* 0x221b5e name-low, 149 B */
extern char stock_capture_h_period[]; /* 0x221bf3 name-medium, 221 B */
extern char stock_capture_source_not_ready[]; /* 0x221cd0 name-medium, 142 B */
extern char stock_output_lock_freq_only_set[]; /* 0x221d99 name-medium, 606 B */
extern char stock_pipe_set_output_mute[]; /* 0x221ff7 name-medium, 430 B */
extern char stock_pipe_source_apply[]; /* 0x222284 name-medium, 62 B */
extern char stock_output_frc_ratio_set[]; /* 0x222366 name-medium, 526 B */
extern char stock_vop_engine_window_timing_write[]; /* 0x222574 name-low, 2231 B */
extern char stock_output_pll_ssc_set[]; /* 0x222e2b name-medium, 436 B */
extern char stock_output_pll_seed_from_input_period[]; /* 0x222fdf name-medium, 590 B */
extern char stock_output_pixel_clock_set[]; /* 0x22322d name-medium, 449 B */
extern char stock_output_frame_sync_set_mode[]; /* 0x2233ee name-low, 3232 B */
extern char stock_window_frame_sync_freerun[]; /* 0x22408e name-medium, 53 B */
extern char stock_display_pipeline_boot_chip_init[]; /* 0x224133 name-low, 792 B */
extern char stock_window_mark_split_column[]; /* 0x22444b name-low, 85 B */
extern char stock_window_count_extra_pipes_with_width[]; /* 0x2244a0 name-low, 73 B */
extern char stock_pipe_line_overflow[]; /* 0x2244e9 name-low, 52 B */
extern char stock_framebuffer_format_bytes_per_pixel[]; /* 0x22451d name-medium, 162 B */
extern char stock_window_active_count[]; /* 0x2245bf name-medium, 65 B */
extern char stock_pipe_attach_to_window[]; /* 0x224600 name-low, 103 B */
extern char stock_pipe_partner_if_free[]; /* 0x224667 name-low, 44 B */
extern char stock_pipe_find_free[]; /* 0x224693 name-low, 59 B */
extern char stock_pipe_pick_free_2_or_3[]; /* 0x2246ce name-low, 36 B */
extern char stock_pipe1_if_free[]; /* 0x2246f2 name-low, 16 B */
extern char stock_pipe3_if_free[]; /* 0x224702 name-low, 16 B */
extern char stock_pipe_first_in_mask_unused[]; /* 0x224712 name-low, 48 B */
extern char stock_pipe_find_free_extra[]; /* 0x224742 name-low, 37 B */
extern char stock_pipe_rects_reset[]; /* 0x22477c name-medium, 63 B */
extern char stock_pipe_rects_swap[]; /* 0x2247bb name-low, 95 B */
extern char stock_pipe_split_fields_reset[]; /* 0x22481a name-low, 48 B */
extern char stock_pipes_set_state[]; /* 0x22484a name-low, 43 B */
extern char stock_pipe_state_from_source_mode[]; /* 0x224875 name-low, 74 B */
extern char stock_window_x_align_not_needed[]; /* 0x2248bf name-low, 101 B */
extern char stock_source_first_free_slot[]; /* 0x224928 name-medium, 61 B */
extern char stock_source_match_for_window[]; /* 0x224a58 name-low, 61 B */
extern char stock_window_split_code[]; /* 0x224a95 name-medium, 89 B */
extern char stock_pipes_mode_word_set[]; /* 0x224aee name-low, 54 B */
extern char stock_engine_slot_find_free[]; /* 0x224b24 name-medium, 37 B */
extern char stock_engine_slots_reset[]; /* 0x224bbf name-low, 90 B */
extern char stock_window_input_mux_setup[]; /* 0x224c19 name-medium, 1315 B */
extern char stock_pipe_set_scaler_field_6c[]; /* 0x22513c name-medium, 106 B */
extern char stock_pipe_set_scaler_field_6e[]; /* 0x2251a6 name-medium, 103 B */
extern char stock_pipe_framebuffer_mode_bits[]; /* 0x22520d name-low, 462 B */
extern char stock_pipe_crop_reg_0303_set[]; /* 0x2253db name-medium, 61 B */
extern char stock_window_engine_slots_free[]; /* 0x225511 name-medium, 240 B */
extern char stock_window_assign_split_input_slots[]; /* 0x225601 name-medium, 594 B */
extern char stock_window_engine_alloc_3[]; /* 0x225853 name-low, 706 B */
extern char stock_window_assign_input_slots_two_part[]; /* 0x225b15 name-low, 541 B */
extern char stock_window_assign_input_slot[]; /* 0x225d32 name-low, 465 B */
extern char stock_window_split_two_pipes[]; /* 0x225f03 name-low, 1023 B */
extern char stock_pipe_setup_window_single[]; /* 0x226302 name-medium, 495 B */
extern char stock_window_geometry_calc[]; /* 0x2264f1 name-medium, 1457 B */
extern char stock_frame_buffer_partition[]; /* 0x226aa2 name-low, 837 B */
extern char stock_window_add_second_pipe[]; /* 0x226de7 name-low, 358 B */
extern char stock_window_add_second_pipe_by_column[]; /* 0x226f4d name-low, 429 B */
extern char stock_pipe_mask_bit_set_0x10_32[]; /* 0x227150 name-low, 132 B */
extern char stock_pipe_soft_reset[]; /* 0x2271d4 name-medium, 293 B */
extern char stock_window_memory_path_enable[]; /* 0x2272f9 name-low, 668 B */
extern char stock_pipe_attach_to_source[]; /* 0x227603 name-medium, 149 B */
extern char stock_window_alloc_extra_pipe[]; /* 0x227698 name-low, 100 B */
extern char stock_windows_allocate_pipes[]; /* 0x2276fc name-low, 171 B */
extern char stock_sources_release_all[]; /* 0x2277a7 name-medium, 81 B */
extern char stock_pipe_detach_from_source[]; /* 0x2277f8 name-medium, 266 B */
extern char stock_window_attach_group_member_pipes[]; /* 0x227902 name-low, 240 B */
extern char stock_window_capture_rect_set[]; /* 0x227a6e name-low, 1061 B */
extern char stock_pipe_capture_window_update[]; /* 0x227e93 name-medium, 122 B */
extern char stock_pipes_line_buffer_split_apply[]; /* 0x227f0d name-low, 274 B */
extern char stock_window_framebuffer_regs_program[]; /* 0x22801f name-low, 4034 B */
extern char stock_pipe_scale_ratio_regs_program[]; /* 0x228fe1 name-low, 3790 B */
extern char stock_window_needs_two_pipes[]; /* 0x229eaf name-medium, 225 B */
extern char stock_window_engine_alloc_2[]; /* 0x229f90 name-medium, 799 B */
extern char stock_window_path_setup[]; /* 0x22a37c name-medium, 3013 B */
extern char stock_window_split_setup_mode3[]; /* 0x22af41 name-low, 2501 B */
extern char stock_window_path_setup_with_extra_arg[]; /* 0x22b906 name-low, 2899 B */
extern char stock_window_split_setup_a[]; /* 0x22c459 name-medium, 1954 B */
extern char stock_window_split_assign_offsets[]; /* 0x22cbfb name-medium, 363 B */
extern char stock_pipe_fb_range_program[]; /* 0x22cd66 name-low, 688 B */
extern char stock_pipes_release[]; /* 0x22d016 name-medium, 340 B */
extern char stock_window_split_setup_b[]; /* 0x22d2e9 name-low, 1743 B */
extern char stock_window_release_extra_pipes[]; /* 0x22d9b8 name-low, 120 B */
extern char stock_window_split_setup_c[]; /* 0x22da30 name-low, 790 B */
extern char stock_window_drop_split_pipe[]; /* 0x22dd46 name-low, 223 B */
extern char stock_window_scaling_setup[]; /* 0x22de25 name-low, 285 B */
extern char stock_window_scaling_update[]; /* 0x22e013 name-medium, 1188 B */
extern char stock_window_records_init[]; /* 0x22eb4d name-medium, 290 B */
extern char stock_pipe_capture_scaler_regs_program[]; /* 0x22ec6f name-medium, 13972 B */
extern char stock_pipe_capture_format_apply[]; /* 0x232303 name-medium, 668 B */
extern char stock_pipe_capture_scaler_apply[]; /* 0x23259f name-medium, 619 B */
extern char stock_hdmi_port_rx_index_get[]; /* 0x232848 name-low, 29 B */
extern char stock_hdmi_port_kind4_pkt_bits56[]; /* 0x232865 name-low, 41 B */
extern char stock_port_pin_is_asserted[]; /* 0x232d14 name-medium, 43 B */
extern char stock_hdmi_infoframe_get_if_received[]; /* 0x232d4f name-medium, 363 B */
extern char stock_hdmi_rx_ports_bringup[]; /* 0x23317b name-low, 495 B */
extern char stock_hdmi_status_poll_step_b[]; /* 0x2334bb name-low, 457 B */
extern char stock_hdmi_packet_monitor_step[]; /* 0x233825 name-medium, 787 B */
extern char stock_simple9_unpack_word[]; /* 0x233c63 name-low, 1938 B */
extern char stock_byte_in_list_2e94b8[]; /* 0x2343f5 name-low, 37 B */
extern char stock_uniformity_grid_checksum[]; /* 0x23441a name-low, 45 B */
extern char stock_uniformity_grid_clear[]; /* 0x23444b name-medium, 75 B */
extern char stock_plane16_to_rgb_triples[]; /* 0x234496 name-medium, 200 B */
extern char stock_uniformity_grid_replicate_levels[]; /* 0x234586 name-low, 65 B */
extern char stock_uniformity_grid_set_default[]; /* 0x2345c7 name-low, 53 B */
extern char stock_uniformity_grid_data_xor[]; /* 0x2345fc name-medium, 50 B */
extern char stock_uniformity_context_init[]; /* 0x234642 name-medium, 419 B */
extern char stock_uniformity_cell_samples_gather[]; /* 0x2347e5 name-low, 291 B */
extern char stock_uniformity_grid_eeprom_read_data[]; /* 0x234b1d name-medium, 25 B */
extern char stock_uniformity_grid_decode[]; /* 0x234e97 name-medium, 483 B */
extern char stock_uniformity_grid_load_eeprom[]; /* 0x23507a name-medium, 303 B */
extern char stock_reg102f_index_clear[]; /* 0x2351a9 name-medium, 66 B */
extern char stock_uniformity_comp_enable_set[]; /* 0x2351eb name-low, 31 B */
extern char stock_demura_grid_geometry_and_load[]; /* 0x23522b name-low, 911 B */
extern char stock_uniformity_grid_write_hw[]; /* 0x2355ba name-medium, 92 B */
extern char stock_uniformity_grid_decode_compressed[]; /* 0x235629 name-none, 610 B */
extern char stock_port3_uniformity_command[]; /* 0x23588b name-medium, 397 B */
extern char stock_ld_spi_buffer_address[]; /* 0x23c283 name-low, 104 B */
extern char stock_ld_set_spi_buffer_address[]; /* 0x23c438 name-low, 105 B */
extern char stock_mspi_reg101192_bit6_set[]; /* 0x23c5ef name-medium, 23 B */
extern char stock_mspi_set_clock_gen[]; /* 0x23c61d name-low, 35 B */
extern char stock_ld_dma_set_trigger_mode[]; /* 0x23c8bb name-medium, 223 B */
extern char stock_ld_dma_spi_command_set[]; /* 0x23c99a name-medium, 331 B */
extern char stock_ld_dma_set_field_101002[]; /* 0x23cae5 name-medium, 32 B */
extern char stock_ld_dma_setup_from_config[]; /* 0x23cb05 name-low, 60 B */
extern char stock_led_driver_startup_states[]; /* 0x23cb5b name-medium, 612 B */
extern char stock_led_table_field4_get[]; /* 0x23d2f3 name-low, 50 B */
extern char stock_led_table_field2_get[]; /* 0x23d325 name-low, 50 B */
extern char stock_led_frame_command_send[]; /* 0x23d357 name-low, 134 B */
extern char stock_set_ld_word_46ba00[]; /* 0x23d3e1 name-medium, 10 B */
extern char stock_ld_mspi_load_config[]; /* 0x23d3f5 name-medium, 57 B */
extern char stock_get_g46b9fe_b[]; /* 0x23d444 name-low, 10 B */
extern char stock_get_g3bea7e_h[]; /* 0x23d462 name-low, 10 B */
extern char stock_get_g3bea7c_h[]; /* 0x23d476 name-low, 10 B */
extern char stock_get_g3bea78_w[]; /* 0x23d494 name-low, 10 B */
extern char stock_get_g3bea76_h[]; /* 0x23d4a8 name-low, 10 B */
extern char stock_get_g46b9fd_b[]; /* 0x23d4bc name-low, 10 B */
extern char stock_ld_curve_write_byte[]; /* 0x23d4c6 name-medium, 33 B */
extern char stock_ld_curve_read_byte[]; /* 0x23d4e7 name-low, 33 B */
extern char stock_ld_dma_start[]; /* 0x23d524 name-medium, 14 B */
extern char stock_ld_set_338c_bit6[]; /* 0x23d5cd name-medium, 17 B */
extern char stock_ld_set_3344_high_nibble[]; /* 0x23d752 name-medium, 22 B */
extern char stock_ld_set_3344_low12[]; /* 0x23d768 name-medium, 19 B */
extern char stock_ld_reset_outputs[]; /* 0x23d77b name-low, 62 B */
extern char stock_ld_shared_block_init[]; /* 0x23d7b9 name-medium, 170 B */
extern char stock_ld_mspi_hw_init[]; /* 0x23d863 name-medium, 168 B */
extern char stock_ld_mspi_init[]; /* 0x23d90b name-low, 413 B */
extern char stock_backlight_test_pattern_select[]; /* 0x23daf4 name-medium, 34 B */
extern char stock_ld_set_dimming_strength[]; /* 0x23db1a name-low, 73 B */
extern char stock_ld_test_mode_set[]; /* 0x23db63 name-low, 70 B */
extern char stock_ld_select_test_mode[]; /* 0x23dba9 name-medium, 135 B */
extern char stock_ld_histogram_matches_fixed_profile[]; /* 0x23dc30 name-low, 333 B */
extern char stock_ld_spi_dma_trigger[]; /* 0x23dd7d name-low, 140 B */
extern char stock_ld_set_enabled[]; /* 0x23de6d name-medium, 59 B */
extern char stock_ld_start[]; /* 0x23def0 name-medium, 53 B */
extern char stock_ld_frame_scheduler[]; /* 0x23df29 name-low, 365 B */
extern char stock_ld_engine_setup[]; /* 0x23e0ce name-medium, 21 B */
extern char stock_uniformity_factory_grid_load[]; /* 0x23e0f7 name-medium, 252 B */
extern char stock_uniformity_comp_select[]; /* 0x23e1f3 name-medium, 583 B */
extern char stock_uniformity_comp_apply[]; /* 0x23e43a name-medium, 48 B */
extern char stock_hdmi_signal_state_code_get[]; /* 0x23e47e name-medium, 247 B */
extern char stock_window_gamma_lut_enable[]; /* 0x23e575 name-medium, 45 B */
extern char stock_window_gamma_lut_load_12bit[]; /* 0x23e5a2 name-medium, 146 B */
extern char stock_window_gamma_lut_load_14bit[]; /* 0x23e634 name-medium, 146 B */
extern char stock_window_degamma_lut_enable[]; /* 0x23e6c6 name-medium, 45 B */
extern char stock_window_apply_input_csc_range[]; /* 0x23e772 name-medium, 106 B */
extern char stock_window_wait_then_set_plane_mask[]; /* 0x23e7dc name-medium, 39 B */
extern char stock_window_set_custom_rgb_offset[]; /* 0x23e803 name-medium, 84 B */
extern char stock_window_degamma_load_raw[]; /* 0x23e8ab name-medium, 59 B */
extern char stock_window_degamma_load_12bit[]; /* 0x23e8e6 name-medium, 59 B */
extern char stock_window_set_picture_controls[]; /* 0x23e9ac name-medium, 194 B */
extern char stock_brightness_apply_if_backlight_on[]; /* 0x23eaf2 name-medium, 58 B */
extern char stock_apply_mode_brightness[]; /* 0x23eb2c name-medium, 344 B */
extern char stock_window_set_sharpness_peaking[]; /* 0x23ec84 name-medium, 64 B */
extern char stock_source_master_pipe_reg_read[]; /* 0x23ecc4 name-medium, 49 B */
extern char stock_port_wait_status_bits[]; /* 0x23ecf5 name-medium, 202 B */
extern char stock_input_special_timing_quirk[]; /* 0x23ee1f name-medium, 479 B */
extern char stock_capture_read_reg_45[]; /* 0x23effe name-medium, 67 B */
extern char stock_input_signal_status_flags[]; /* 0x23f041 name-low, 415 B */
extern char stock_input_timing_changed[]; /* 0x23f1e0 name-low, 721 B */
extern char stock_window_signal_status_update[]; /* 0x23f4b1 name-medium, 483 B */
extern char stock_window_signal_reset[]; /* 0x23f694 name-low, 825 B */
extern char stock_window_signal_event_step_b[]; /* 0x23fb1e name-low, 1441 B */
extern char stock_window_input_scan_step_a[]; /* 0x2400bf name-low, 1489 B */
extern char stock_pwm_channel_from_mask[]; /* 0x240690 name-low, 183 B */
extern char stock_pwm_period_get[]; /* 0x240747 name-medium, 51 B */
extern char stock_pwm_phase_get[]; /* 0x24077a name-medium, 51 B */
extern char stock_pwm_set_103ccd_bit0[]; /* 0x2407ad name-medium, 66 B */
extern char stock_pwm_output_enable_set[]; /* 0x2407ef name-medium, 436 B */
extern char stock_pwm_set_polarity_or_mode[]; /* 0x2409a3 name-medium, 148 B */
extern char stock_pwm_write_duty_count[]; /* 0x240a37 name-medium, 253 B */
extern char stock_pwm_set_duty8[]; /* 0x240b34 name-medium, 129 B */
extern char stock_pwm_phase_shift_set[]; /* 0x240bb5 name-medium, 168 B */
extern char stock_pwm_set_frequency[]; /* 0x240c5d name-medium, 342 B */
extern char stock_pwm_set_sync_mode[]; /* 0x240db3 name-medium, 509 B */
extern char stock_pwm_channel_configure[]; /* 0x240fb0 name-low, 108 B */
extern char stock_indirect_table_index_calc[]; /* 0x24102f name-medium, 252 B */
extern char stock_indirect_table_write_101c66[]; /* 0x24112b name-medium, 193 B */
extern char stock_set_group_102f_40902b_registers[]; /* 0x2411ec name-medium, 234 B */
extern char stock_window_input_csc_select[]; /* 0x2412d6 name-low, 379 B */
extern char stock_scaler_blank_mode_set[]; /* 0x241451 name-low, 122 B */
extern char stock_window_input_capture_rect_get[]; /* 0x24154b name-low, 362 B */
extern char stock_output_timing_clock_init[]; /* 0x2416db name-medium, 70 B */
extern char stock_pipes_clear_capture_events[]; /* 0x241721 name-medium, 215 B */
extern char stock_window_frame_sync_select[]; /* 0x2417f8 name-medium, 346 B */
extern char stock_pwm_boot_init[]; /* 0x241952 name-low, 103 B */
extern char stock_display_pipeline_init[]; /* 0x2419b9 name-low, 324 B */
extern char stock_wake_cause_word_get[]; /* 0x241b07 name-medium, 23 B */
extern char stock_boot_trim_search[]; /* 0x241b1e name-medium, 375 B */
extern char stock_mainloop_mirror_state_to_indirect_regs[]; /* 0x241c95 name-medium, 1690 B */
extern char stock_mmio_alias_read_u8[]; /* 0x24232f name-medium, 12 B */
extern char stock_riu_update_bits_u8_locked[]; /* 0x24256b name-medium, 216 B */
extern char stock_sar_adc_read[]; /* 0x242774 name-medium, 131 B */
extern char stock_reg_broadcast_mask_set[]; /* 0x2427f7 name-low, 23 B */
extern char stock_reg_read24[]; /* 0x242848 name-low, 68 B */
extern char stock_reg_write24_masked[]; /* 0x2428c7 name-low, 83 B */
extern char stock_reg_read32[]; /* 0x24291a name-low, 90 B */
extern char stock_riu_write_u32[]; /* 0x242974 name-low, 69 B */
extern char stock_reg_write_masked_u32[]; /* 0x2429b9 name-low, 96 B */
extern char stock_lock_counter_increment[]; /* 0x242a19 name-medium, 16 B */
extern char stock_queued_reg_write_u16[]; /* 0x242a33 name-medium, 78 B */
extern char stock_queued_reg_write_u8_masked[]; /* 0x242a81 name-medium, 24 B */
extern char stock_queued_reg_write_u32[]; /* 0x242a99 name-medium, 126 B */
extern char stock_queued_reg_write_u16_direct[]; /* 0x242b17 name-medium, 71 B */
extern char stock_queued_reg_write_u8[]; /* 0x242b5e name-medium, 28 B */
extern char stock_queued_reg_set_clear_bits[]; /* 0x242b7a name-medium, 63 B */
extern char stock_window_set_byte_90[]; /* 0x242cab name-low, 22 B */
extern char stock_window_is_used[]; /* 0x242d14 name-medium, 21 B */
extern char stock_window_source_get[]; /* 0x242d29 name-low, 24 B */
extern char stock_window_record_init[]; /* 0x242d57 name-low, 152 B */
extern char stock_input_table_set_words_14_16[]; /* 0x242ece name-low, 24 B */
extern char stock_window_source_csc_table_set[]; /* 0x242f23 name-low, 40 B */
extern char stock_window_input_get_word_40[]; /* 0x242f4b name-low, 40 B */
extern char stock_source_record_flags17_get[]; /* 0x242f73 name-low, 30 B */
extern char stock_window_set_capture_chroma_bits[]; /* 0x243006 name-low, 201 B */
extern char stock_window_plane_enable_mask_write[]; /* 0x243159 name-medium, 256 B */
extern char stock_window_pipes_disable_step[]; /* 0x243259 name-medium, 77 B */
extern char stock_source_group_set[]; /* 0x2432a6 name-low, 307 B */
extern char stock_window_rect_20_set[]; /* 0x2433f7 name-low, 30 B */
extern char stock_window_get_rect_20[]; /* 0x243415 name-low, 30 B */
extern char stock_capture12_signal_present[]; /* 0x243433 name-medium, 104 B */
extern char stock_window_select_set[]; /* 0x24349b name-medium, 131 B */
extern char stock_window_source_colour_format_get[]; /* 0x24351e name-low, 72 B */
extern char stock_window_get_range_flag[]; /* 0x243566 name-medium, 144 B */
extern char stock_window_get_source_color_format[]; /* 0x2435f6 name-medium, 88 B */
extern char stock_window_source_status_nonzero[]; /* 0x2436ac name-medium, 76 B */
extern char stock_window_set_color_format[]; /* 0x2436f8 name-medium, 48 B */
extern char stock_window_port_signal_present[]; /* 0x243728 name-medium, 48 B */
extern char stock_window_set_mute[]; /* 0x243826 name-medium, 237 B */
extern char stock_source_signal_loss_blank_windows[]; /* 0x243913 name-low, 158 B */
extern char stock_window_signal_setup_step[]; /* 0x2439b1 name-medium, 1221 B */
extern char stock_display_layout_reconfigure[]; /* 0x243e76 name-low, 308 B */
extern char stock_window_pick_x_align_mask[]; /* 0x243faa name-medium, 61 B */
extern char stock_window_rebind_source[]; /* 0x243fe7 name-low, 253 B */
extern char stock_osd_dma_set_102902_bits20[]; /* 0x2440e4 name-medium, 18 B */
extern char stock_osd_dma_set_102902_depth[]; /* 0x2440f6 name-medium, 29 B */
extern char stock_dma_reg_10297e_set[]; /* 0x244163 name-medium, 16 B */
extern char stock_overlay_engine_init[]; /* 0x244193 name-medium, 603 B */
extern char stock_bit_of_u8[]; /* 0x244440 name-low, 28 B */
extern char stock_source_vrr_active[]; /* 0x24445c name-medium, 106 B */
extern char stock_delay_units_232[]; /* 0x2448e0 name-low, 59 B */
extern char stock_eeprom_i2c_read_byte[]; /* 0x24497f name-low, 241 B */
extern char stock_eeprom_i2c_write_bytes[]; /* 0x244b40 name-low, 70 B */
extern char stock_eeprom_i2c_stop[]; /* 0x244b86 name-low, 100 B */
extern char stock_eeprom_i2c_read_bytes[]; /* 0x244bea name-low, 81 B */
extern char stock_eeprom_i2c_bus_recover[]; /* 0x244c3b name-medium, 152 B */
extern char stock_eeprom_i2c_address[]; /* 0x244d60 name-medium, 150 B */
extern char stock_eeprom_read_block_debug_print[]; /* 0x244df6 name-medium, 378 B */
extern char stock_eeprom_write[]; /* 0x244f70 name-medium, 397 B */
extern char stock_xc_irq_service_body[]; /* 0x245128 name-low, 169 B */
extern char stock_xc_irq_service_thunk_0x77[]; /* 0x2451d1 name-low, 15 B */
extern char stock_ld_spi_dma_frame_step[]; /* 0x2451e0 name-none, 679 B */
extern char stock_irq_handlers_attach[]; /* 0x24565d name-medium, 83 B */
extern char stock_panel_clear_902f28_bit4[]; /* 0x2456b0 name-medium, 16 B */
extern char stock_delay_nop[]; /* 0x245a61 name-low, 4 B */
extern char stock_wait_busy_flag_clear_set_timeout[]; /* 0x245a65 name-low, 30 B */
extern char stock_wait_busy_window_ready_with_timeout[]; /* 0x245a83 name-low, 117 B */
extern char stock_countdown_46bb66_wait[]; /* 0x245af8 name-medium, 22 B */
extern char stock_delay_loop_n[]; /* 0x245b24 name-low, 47 B */
extern char stock_wait_frame_edge[]; /* 0x245b53 name-medium, 138 B */
extern char stock_wait_vsync_edge_pair[]; /* 0x245bdd name-medium, 117 B */
extern char stock_wait_engine1_flag_clear[]; /* 0x245c52 name-low, 84 B */
extern char stock_input_mode_get_word_4[]; /* 0x245cac name-low, 40 B */
extern char stock_input_mode_capture_offset_b[]; /* 0x245cd4 name-medium, 32 B */
extern char stock_input_mode_is_in_group_7_18[]; /* 0x245d3c name-low, 27 B */
extern char stock_window_multi_in_mode_detect[]; /* 0x245d57 name-medium, 2548 B */
extern char stock_flash_desc_copy[]; /* 0x2467ca name-medium, 81 B */
extern char stock_spi_nand_address_translate[]; /* 0x246825 name-medium, 202 B */
extern char stock_spi_flash_desc_command_run[]; /* 0x2468ef name-none, 709 B */
extern char stock_wait_spi_ready_poll[]; /* 0x246bb4 name-medium, 138 B */
extern char stock_flash_cmd_24[]; /* 0x246d28 name-medium, 273 B */
extern char stock_spi_flash_write_status_issi[]; /* 0x246e39 name-low, 793 B */
extern char stock_flash_read_status[]; /* 0x247152 name-low, 434 B */
extern char stock_spi_nand_page_program[]; /* 0x247304 name-none, 455 B */
extern char stock_spi_nand_page_read[]; /* 0x2474cb name-none, 458 B */
extern char stock_periph_regs_1380_instance_init[]; /* 0x247695 name-medium, 1526 B */
extern char stock_spi_flash_status_clear_if_set[]; /* 0x247c8b name-medium, 67 B */
extern char stock_spi_flash_status_set_e0_c0[]; /* 0x247cce name-medium, 70 B */
extern char stock_spi_flash_status_set_94[]; /* 0x247d14 name-medium, 100 B */
extern char stock_spi_flash_status_protect_by_device[]; /* 0x247db8 name-medium, 305 B */
extern char stock_spi_flash_status_protect_e8[]; /* 0x247ee9 name-low, 64 B */
extern char stock_spi_flash_protect_apply[]; /* 0x247f69 name-medium, 172 B */
extern char stock_flash_status_write_variant[]; /* 0x248015 name-medium, 118 B */
extern char stock_flash_unprotect_by_vendor[]; /* 0x24808b name-medium, 237 B */
extern char stock_spi_nand_block_erase[]; /* 0x248178 name-low, 576 B */
extern char stock_spi_flash_sector_erase[]; /* 0x2483b8 name-none, 632 B */
extern char stock_flash_cmd_4b_read_byte[]; /* 0x2487c8 name-low, 327 B */
extern char stock_spi_controller_fixed_transaction[]; /* 0x24890f name-medium, 358 B */
extern char stock_flash_probe_winbond[]; /* 0x248a75 name-medium, 414 B */
extern char stock_flash_probe_amic[]; /* 0x248c13 name-low, 341 B */
extern char stock_spi_flash_id_is_vendor_1c[]; /* 0x248d68 name-low, 341 B */
extern char stock_spi_flash_id_is_vendor_c2[]; /* 0x248ebd name-low, 341 B */
extern char stock_spi_flash_id_is_vendor_bf[]; /* 0x249012 name-low, 341 B */
extern char stock_flash_probe_issi_pmc[]; /* 0x249167 name-medium, 427 B */
extern char stock_spi_flash_chip_select[]; /* 0x2493d6 name-medium, 97 B */
extern char stock_spi_flash_load_chip_params[]; /* 0x249437 name-medium, 108 B */
extern char stock_spi_flash_identify[]; /* 0x2494a3 name-low, 774 B */
extern char stock_eeprom_read_u8[]; /* 0x2497ba name-low, 15 B */
extern char stock_eeprom_write_protected[]; /* 0x2497c9 name-medium, 100 B */
extern char stock_eeprom_write_u16[]; /* 0x24982d name-medium, 90 B */
extern char stock_eeprom_write_u8[]; /* 0x249887 name-medium, 90 B */
extern char stock_panel_power_off[]; /* 0x2498e1 name-medium, 190 B */
extern char stock_gpio_42c_bit0_on[]; /* 0x24999f name-low, 34 B */
extern char stock_panel_power_on[]; /* 0x2499e3 name-medium, 338 B */
extern char stock_eeprom_load_range[]; /* 0x249b35 name-medium, 90 B */
extern char stock_eeprom_write_changed[]; /* 0x249b8f name-low, 280 B */
extern char stock_eeprom_save_range[]; /* 0x249ca7 name-medium, 269 B */
extern char stock_dlc_curve_slew[]; /* 0x249dd6 name-medium, 216 B */
extern char stock_dlc_update[]; /* 0x249eae name-medium, 36 B */
extern char stock_dlc_main_loop_step[]; /* 0x249ed2 name-medium, 63 B */
extern char stock_pq_map_input_code[]; /* 0x249f43 name-medium, 201 B */
extern char stock_pq_sram_y_write[]; /* 0x24a871 name-medium, 458 B */
extern char stock_pq_sram_c_write[]; /* 0x24aa3b name-medium, 465 B */
extern char stock_pq_write_source_type[]; /* 0x24ac0c name-medium, 80 B */
extern char stock_pq_main_read_column[]; /* 0x24ad1c name-medium, 152 B */
extern char stock_pq_main_set_info[]; /* 0x24adb4 name-medium, 29 B */
extern char stock_pq_sram_write_dispatch_247618[]; /* 0x24ae18 name-medium, 369 B */
extern char stock_pq_table_write_column[]; /* 0x24af89 name-medium, 1276 B */
extern char stock_pq_main_load_tables[]; /* 0x24b485 name-medium, 325 B */
extern char stock_pq_main_load_common_tables[]; /* 0x24b5ca name-low, 297 B */
extern char stock_pq_sram_write_dispatch_247fe5[]; /* 0x24b7e5 name-medium, 369 B */
extern char stock_pq_load_table_ex[]; /* 0x24b956 name-medium, 1276 B */
extern char stock_pq_ex_load_tables[]; /* 0x24be52 name-low, 325 B */
extern char stock_pq_ex_load_common_tables[]; /* 0x24bf97 name-low, 258 B */
extern char stock_pq_table_fetch_shadow[]; /* 0x24c0c6 name-low, 131 B */
extern char stock_pq_sram_write_dispatch_248a55[]; /* 0x24c255 name-medium, 369 B */
extern char stock_pq_load_table_main[]; /* 0x24c3c6 name-medium, 1276 B */
extern char stock_pq_sub_load_tables[]; /* 0x24c8c2 name-low, 325 B */
extern char stock_pq_sub_load_common_tables[]; /* 0x24ca07 name-low, 297 B */
extern char stock_pq_sram_write_dispatch_249422[]; /* 0x24cc22 name-medium, 369 B */
extern char stock_pq_load_table_sub_ex[]; /* 0x24cd93 name-medium, 1276 B */
extern char stock_pq_sub_ex_load_tables[]; /* 0x24d28f name-low, 325 B */
extern char stock_pq_sub_ex_load_common_tables[]; /* 0x24d3d4 name-low, 258 B */
extern char stock_clamp_s32[]; /* 0x24d4d6 name-low, 16 B */
extern char stock_max_s32[]; /* 0x24d4e6 name-low, 8 B */
extern char stock_max3_s32[]; /* 0x24d4ee name-low, 24 B */
extern char stock_min_s32[]; /* 0x24d506 name-low, 8 B */
extern char stock_min3_s32[]; /* 0x24d50e name-low, 24 B */
extern char stock_detected_value_debounce[]; /* 0x24d7e8 name-low, 96 B */
extern char stock_statistics_peak_position_filter_a[]; /* 0x24d848 name-low, 356 B */
extern char stock_stat_bin_candidate_arbiter[]; /* 0x24d9ac name-low, 634 B */
extern char stock_debounce_mode_value[]; /* 0x24dc26 name-medium, 96 B */
extern char stock_statistics_peak_position_filter_b[]; /* 0x24dc86 name-low, 356 B */
extern char stock_scene_change_detect_32bin[]; /* 0x24ddea name-medium, 89 B */
extern char stock_adaptive_frame_config_set[]; /* 0x24de43 name-low, 13 B */
extern char stock_read_32bin_statistics[]; /* 0x24de50 name-medium, 1490 B */
extern char stock_dbk_vwidth_detect_hw[]; /* 0x24e467 name-low, 1179 B */
extern char stock_dbk_vwidth_update[]; /* 0x24e902 name-medium, 156 B */
extern char stock_dbk_hwidth_detect_hw[]; /* 0x24e99e name-low, 2076 B */
extern char stock_dbk_hwidth_normalise_fallback[]; /* 0x24f1ba name-medium, 286 B */
extern char stock_stat_1a_dc_average[]; /* 0x24f2d8 name-medium, 67 B */
extern char stock_pq_stat_frame_count[]; /* 0x24f31b name-low, 39 B */
extern char stock_pq_stat_read_22bit[]; /* 0x24f390 name-low, 109 B */
extern char stock_pq_adaptive_enable_flags[]; /* 0x24f3fd name-low, 36 B */
extern char stock_sum_register_over_pipes[]; /* 0x24f421 name-low, 229 B */
extern char stock_ports_sum_counters_0a30_0a34[]; /* 0x24f506 name-medium, 49 B */
extern char stock_dbk_vwidth_apply[]; /* 0x24f537 name-low, 1004 B */
extern char stock_dbk_hwidth_apply[]; /* 0x24f923 name-low, 943 B */
extern char stock_statistics_peak_window_select_b[]; /* 0x24fcd2 name-medium, 1235 B */
extern char stock_statistics_peak_window_select[]; /* 0x2501a5 name-medium, 1372 B */
extern char stock_deblock_width_apply[]; /* 0x250701 name-medium, 69 B */
extern char stock_dbk_hwidth_update[]; /* 0x250746 name-medium, 140 B */
extern char stock_statistics_capture_step_bk60[]; /* 0x2507d2 name-low, 237 B */
extern char stock_statistics_capture_step_bk0c[]; /* 0x2508bf name-low, 232 B */
extern char stock_dbk_frame_step[]; /* 0x2509a7 name-medium, 669 B */
extern char stock_adaptive_noise_level_step[]; /* 0x250c44 name-low, 761 B */
extern char stock_sdhd_detect_step[]; /* 0x250f3d name-low, 683 B */
extern char stock_adaptive_adjust_22_3c[]; /* 0x2511e8 name-low, 216 B */
extern char stock_adaptive_motion_level_step[]; /* 0x2512c0 name-low, 231 B */
extern char stock_xc_write_window_pipes[]; /* 0x2513a7 name-medium, 227 B */
extern char stock_adaptive_adjust_22_02_14[]; /* 0x25148a name-low, 261 B */
extern char stock_adaptive_picture_frame_task[]; /* 0x2515a1 name-low, 429 B */
extern char stock_stub_return0_timing[]; /* 0x251760 name-low, 4 B */
extern char stock_select_timing_mode_index[]; /* 0x251764 name-low, 811 B */
extern char stock_window_sum_reg_over_odd_pipes[]; /* 0x251aa8 name-medium, 183 B */
extern char stock_window_adaptive_filter_run[]; /* 0x251b5f name-low, 5844 B */
extern char stock_window_adaptive_frame_run[]; /* 0x253233 name-medium, 68 B */
extern char stock_pq_deint_memformat_select[]; /* 0x253277 name-medium, 2573 B */
extern char stock_pq_main_ex_common_tables_init[]; /* 0x253c84 name-medium, 2061 B */
extern char stock_pq_table_info_init[]; /* 0x2544cb name-low, 850 B */
extern char stock_pq_set_mode_info[]; /* 0x25481d name-medium, 891 B */
extern char stock_pq_get_scaling_byte_a[]; /* 0x254b98 name-medium, 56 B */
extern char stock_pq_get_scaling_byte_b[]; /* 0x254bd0 name-medium, 68 B */
extern char stock_pq_get_stride_byte[]; /* 0x254c14 name-medium, 56 B */
extern char stock_pq_set_window_mode[]; /* 0x254c4c name-medium, 85 B */
extern char stock_pq_load_one_table[]; /* 0x254ca1 name-medium, 184 B */
extern char stock_pq_init[]; /* 0x2553a3 name-medium, 294 B */
extern char stock_window_adaptive_periodic[]; /* 0x2554e7 name-medium, 538 B */
extern char stock_window_pipe_mask_pair_resolve[]; /* 0x255701 name-none, 662 B */
extern char stock_window_load_scaling_filters[]; /* 0x255b0a name-medium, 509 B */
extern char stock_pq_window_load[]; /* 0x255d07 name-low, 887 B */
extern char stock_font_row12_unpack[]; /* 0x2561e5 name-low, 59 B */
extern char stock_font_row12_unpack_pair[]; /* 0x256220 name-low, 53 B */
extern char stock_glyph_2bpp_set_pixel_mask[]; /* 0x256255 name-low, 60 B */
extern char stock_zui_callback_3c7788_1[]; /* 0x256659 name-low, 17 B */
extern char stock_osd_font_2bpp_page_upload_a[]; /* 0x256af7 name-none, 472 B */
extern char stock_osd_font_2bpp_page_upload_b[]; /* 0x256ccf name-none, 456 B */
extern char stock_osd_font_load_shadow[]; /* 0x257163 name-low, 932 B */
extern char stock_font_upload_glyph_hshift[]; /* 0x257507 name-low, 540 B */
extern char stock_osd_font_upload_six_cells_0xa2[]; /* 0x257723 name-low, 438 B */
extern char stock_osd_font_load_offset[]; /* 0x257c9a name-low, 862 B */
extern char stock_font_upload_glyph_vshift[]; /* 0x257ff8 name-low, 567 B */
extern char stock_osd_font_page_load[]; /* 0x2582f2 name-none, 476 B */
extern char stock_osd_menu_page_draw[]; /* 0x258739 name-medium, 1210 B */
extern char stock_zui_callback_3c422c_6[]; /* 0x258fc1 name-low, 8 B */
extern char stock_zui_callback_3c43c4_1[]; /* 0x258fc9 name-low, 8 B */
extern char stock_zui_callback_3c4784_4[]; /* 0x258fd1 name-low, 8 B */
extern char stock_zui_callback_3c4784_12[]; /* 0x258fd9 name-low, 14 B */
extern char stock_zui_callback_3c4784_10[]; /* 0x258fe7 name-low, 40 B */
extern char stock_zui_callback_3c4784_15[]; /* 0x259016 name-low, 40 B */
extern char stock_zui_callback_3c4e4c_12[]; /* 0x259045 name-low, 11 B */
extern char stock_zui_callback_3c4e4c_13[]; /* 0x259050 name-low, 11 B */
extern char stock_zui_callback_3c517c_0[]; /* 0x2590b6 name-low, 28 B */
extern char stock_zui_callback_3c5544_28[]; /* 0x2590d2 name-low, 11 B */
extern char stock_zui_callback_3c5700_0[]; /* 0x2590dd name-low, 11 B */
extern char stock_zui_callback_3c5544_9[]; /* 0x2590e8 name-low, 11 B */
extern char stock_zui_callback_3c5544_11[]; /* 0x2590f3 name-low, 11 B */
extern char stock_zui_callback_3c5544_5[]; /* 0x2590fe name-low, 11 B */
extern char stock_zui_callback_3c5544_7[]; /* 0x259109 name-low, 11 B */
extern char stock_zui_callback_3c5760_0[]; /* 0x259114 name-low, 11 B */
extern char stock_zui_callback_3c5544_30[]; /* 0x25911f name-low, 11 B */
extern char stock_zui_callback_3c57c0_0[]; /* 0x25912a name-low, 11 B */
extern char stock_zui_callback_3c5544_32[]; /* 0x259135 name-low, 11 B */
extern char stock_zui_callback_3c5820_0[]; /* 0x259140 name-low, 11 B */
extern char stock_zui_callback_3c5544_34[]; /* 0x25914b name-low, 11 B */
extern char stock_zui_callback_3c5544_22[]; /* 0x259156 name-low, 11 B */
extern char stock_zui_callback_3c5544_24[]; /* 0x259161 name-low, 11 B */
extern char stock_zui_callback_3c5880_0[]; /* 0x25916c name-low, 33 B */
extern char stock_zui_callback_3c5880_2[]; /* 0x25918d name-low, 33 B */
extern char stock_zui_callback_3c7a88_0[]; /* 0x2591ae name-low, 38 B */
extern char stock_zui_callback_3c6cac_2[]; /* 0x25921c name-low, 18 B */
extern char stock_zui_callback_3c6cac_4[]; /* 0x259233 name-low, 18 B */
extern char stock_zui_callback_3c6cac_6[]; /* 0x25924a name-low, 18 B */
extern char stock_zui_callback_3c6cac_8[]; /* 0x259261 name-low, 18 B */
extern char stock_zui_callback_3c6cac_10[]; /* 0x259278 name-low, 18 B */
extern char stock_zui_callback_3c6cac_12[]; /* 0x25928f name-low, 18 B */
extern char stock_zui_callback_3c6cac_14[]; /* 0x2592a6 name-low, 18 B */
extern char stock_zui_callback_3c6cac_16[]; /* 0x2592bd name-low, 8 B */
extern char stock_zui_callback_3c6cac_18[]; /* 0x2592c5 name-low, 8 B */
extern char stock_zui_callback_3c6cac_20[]; /* 0x2592cd name-low, 8 B */
extern char stock_zui_callback_3c7a88_6[]; /* 0x2593a4 name-low, 26 B */
extern char stock_zui_callback_3c7a88_2[]; /* 0x2593c3 name-low, 8 B */
extern char stock_zui_callback_3c7a88_3[]; /* 0x2593d0 name-low, 8 B */
extern char stock_zui_callback_3c7a88_7[]; /* 0x2593dd name-low, 8 B */
extern char stock_zui_callback_3c7a88_8[]; /* 0x2593ea name-low, 8 B */
extern char stock_zui_callback_3c7a88_5[]; /* 0x259434 name-low, 11 B */
extern char stock_zui_callback_3c7a88_9[]; /* 0x25943f name-low, 8 B */
extern char stock_zui_callback_3c7788_4[]; /* 0x25944c name-low, 36 B */
extern char stock_zui_callback_3c75d4_0[]; /* 0x25947b name-low, 28 B */
extern char stock_zui_callback_3c75d4_1[]; /* 0x259497 name-low, 11 B */
extern char stock_zui_callback_3c76b4_0[]; /* 0x2594e1 name-low, 28 B */
extern char stock_zui_callback_3c7788_2[]; /* 0x2594fd name-low, 35 B */
extern char stock_zui_callback_3c7a88_10[]; /* 0x259526 name-low, 37 B */
extern char stock_zui_callback_3c7a88_18[]; /* 0x2595cc name-low, 36 B */
extern char stock_zui_callback_3c7c5c_0[]; /* 0x259678 name-low, 40 B */
extern char stock_zui_callback_3c7c5c_2[]; /* 0x2596a0 name-low, 37 B */
extern char stock_zui_callback_3c7c5c_4[]; /* 0x2596c5 name-low, 37 B */
extern char stock_zui_callback_3c7c5c_6[]; /* 0x2596ea name-low, 40 B */
extern char stock_deferred_save_flag_set[]; /* 0x259722 name-low, 12 B */
extern char stock_osd_menu_state_clear[]; /* 0x25972e name-medium, 68 B */
extern char stock_osd_set_popup_timeout[]; /* 0x259d59 name-medium, 161 B */
extern char stock_osd_timeout_close_step[]; /* 0x259f98 name-medium, 362 B */
extern char stock_osd_timeout_handler[]; /* 0x25a102 name-medium, 1282 B */
extern char stock_zui_getter_3c4a34_3[]; /* 0x25b296 name-low, 10 B */
extern char stock_zui_getter_3c4a34_4[]; /* 0x25b2a0 name-low, 10 B */
extern char stock_zui_callback_3c4130_1[]; /* 0x25b2aa name-low, 38 B */
extern char stock_zui_callback_3c4784_16[]; /* 0x25b2e4 name-low, 27 B */
extern char stock_zui_callback_3c46dc_0[]; /* 0x25b2ff name-low, 38 B */
extern char stock_zui_getter_3c4784_1[]; /* 0x25b401 name-low, 10 B */
extern char stock_zui_getter_3c4784_2[]; /* 0x25b40b name-low, 10 B */
extern char stock_zui_getter_3c4784_3[]; /* 0x25b415 name-low, 10 B */
extern char stock_zui_getter_3c4784_5[]; /* 0x25b41f name-low, 10 B */
extern char stock_zui_getter_3c4784_6[]; /* 0x25b429 name-low, 10 B */
extern char stock_zui_getter_3c4784_7[]; /* 0x25b433 name-low, 10 B */
extern char stock_zui_getter_3c4784_8[]; /* 0x25b43d name-low, 10 B */
extern char stock_zui_getter_3c4130_5[]; /* 0x25b447 name-low, 10 B */
extern char stock_zui_getter_3c4130_7[]; /* 0x25b489 name-low, 10 B */
extern char stock_zui_getter_3c4a34_5[]; /* 0x25b493 name-low, 10 B */
extern char stock_zui_getter_3c4a34_6[]; /* 0x25b49d name-low, 10 B */
extern char stock_zui_callback_3c4c08_0[]; /* 0x25b4a7 name-low, 28 B */
extern char stock_zui_getter_3c4c08_1[]; /* 0x25b4cd name-low, 10 B */
extern char stock_zui_callback_3c4a34_2[]; /* 0x25b4d7 name-low, 28 B */
extern char stock_zui_getter_3c6be0_1[]; /* 0x25b4fd name-low, 10 B */
extern char stock_zui_getter_3c6cac_1[]; /* 0x25b507 name-low, 10 B */
extern char stock_zui_getter_3c6cac_3[]; /* 0x25b511 name-low, 10 B */
extern char stock_zui_getter_3c6cac_5[]; /* 0x25b51b name-low, 10 B */
extern char stock_zui_getter_3c6cac_7[]; /* 0x25b525 name-low, 10 B */
extern char stock_zui_getter_3c6cac_9[]; /* 0x25b52f name-low, 10 B */
extern char stock_zui_getter_3c6cac_11[]; /* 0x25b539 name-low, 10 B */
extern char stock_zui_getter_3c6cac_13[]; /* 0x25b543 name-low, 10 B */
extern char stock_zui_getter_3c6cac_15[]; /* 0x25b54d name-low, 10 B */
extern char stock_zui_callback_3c4c80_0[]; /* 0x25b557 name-low, 28 B */
extern char stock_zui_callback_3c4c80_1[]; /* 0x25b57d name-low, 28 B */
extern char stock_zui_callback_3c4c80_2[]; /* 0x25b5a3 name-low, 28 B */
extern char stock_zui_callback_3c7a88_11[]; /* 0x25b5c9 name-low, 35 B */
extern char stock_zui_callback_3c7a88_13[]; /* 0x25b5f6 name-low, 35 B */
extern char stock_zui_callback_3c7a88_15[]; /* 0x25b623 name-low, 35 B */
extern char stock_zui_callback_3c7a88_17[]; /* 0x25b650 name-low, 35 B */
extern char stock_zui_callback_3c7a88_19[]; /* 0x25b67d name-low, 35 B */
extern char stock_zui_callback_3c7a88_21[]; /* 0x25b6aa name-low, 35 B */
extern char stock_zui_getter_3c7c5c_1[]; /* 0x25b865 name-low, 10 B */
extern char stock_zui_getter_3c7c5c_3[]; /* 0x25b86f name-low, 10 B */
extern char stock_zui_getter_3c7c5c_5[]; /* 0x25b879 name-low, 10 B */
extern char stock_zui_getter_3c7c5c_7[]; /* 0x25b883 name-low, 10 B */
extern char stock_zui_getter_3c7230_3[]; /* 0x25b88d name-low, 10 B */
extern char stock_zui_getter_3c7230_4[]; /* 0x25b897 name-low, 10 B */
extern char stock_zui_getter_3c7230_5[]; /* 0x25b8a1 name-low, 10 B */
extern char stock_zui_getter_3c7230_6[]; /* 0x25b8ab name-low, 10 B */
extern char stock_zui_getter_3c7230_7[]; /* 0x25b8b5 name-low, 10 B */
extern char stock_zui_getter_3c7230_8[]; /* 0x25b8bf name-low, 10 B */
extern char stock_osd_pool_string_find[]; /* 0x25b8c9 name-low, 111 B */
extern char stock_osd_pool_string_concat[]; /* 0x25b938 name-low, 214 B */
extern char stock_osd_menu_value_rows_draw[]; /* 0x25bedc name-medium, 1159 B */
extern char stock_zui_callback_3c7788_3[]; /* 0x25c529 name-low, 4 B */
extern char stock_osd_draw_input_timing[]; /* 0x25c6e4 name-medium, 637 B */
extern char stock_osd_page_text_render[]; /* 0x25ca46 name-medium, 523 B */
extern char stock_osd_cjk_pool_string_find[]; /* 0x25ce11 name-medium, 156 B */
extern char stock_osd_cjk_pool_string_concat[]; /* 0x25cead name-low, 439 B */
extern char stock_osd_cjk_string_compose[]; /* 0x25d064 name-none, 630 B */
extern char stock_osd_cjk_row_strings_layout[]; /* 0x25d818 name-low, 219 B */
extern char stock_get_g52de11_b[]; /* 0x25da2e name-low, 10 B */
extern char stock_zui_getter_3c4130_2[]; /* 0x25da38 name-low, 10 B */
extern char stock_zui_getter_3c4130_4[]; /* 0x25da42 name-low, 10 B */
extern char stock_zui_getter_3c422c_0[]; /* 0x25db24 name-low, 27 B */
extern char stock_zui_getter_3c422c_1[]; /* 0x25db3f name-low, 27 B */
extern char stock_zui_getter_3c422c_3[]; /* 0x25db5a name-low, 27 B */
extern char stock_zui_getter_3c422c_5[]; /* 0x25db75 name-low, 27 B */
extern char stock_zui_getter_3c43c4_0[]; /* 0x25dc2c name-low, 27 B */
extern char stock_zui_getter_3c45ec_0[]; /* 0x25dc47 name-low, 27 B */
extern char stock_zui_getter_3c45ec_1[]; /* 0x25dc62 name-low, 27 B */
extern char stock_zui_getter_3c45ec_2[]; /* 0x25dc7d name-low, 27 B */
extern char stock_zui_getter_3c45ec_3[]; /* 0x25dc98 name-low, 27 B */
extern char stock_zui_getter_3c45ec_4[]; /* 0x25dcb3 name-low, 27 B */
extern char stock_zui_getter_3c4434_1[]; /* 0x25dd0a name-low, 27 B */
extern char stock_zui_getter_3c4434_2[]; /* 0x25dd25 name-low, 27 B */
extern char stock_zui_getter_3c4434_3[]; /* 0x25dd40 name-low, 27 B */
extern char stock_zui_getter_3c4674_0[]; /* 0x25dd5b name-low, 10 B */
extern char stock_zui_getter_3c4514_0[]; /* 0x25dd65 name-low, 27 B */
extern char stock_zui_getter_3c7230_2[]; /* 0x25de8e name-low, 27 B */
extern char stock_zui_getter_3c7230_0[]; /* 0x25dea9 name-low, 27 B */
extern char stock_zui_getter_3c7230_1[]; /* 0x25dec4 name-low, 27 B */
extern char stock_zui_getter_3c708c_0[]; /* 0x25dedf name-low, 27 B */
extern char stock_zui_getter_3c708c_1[]; /* 0x25defa name-low, 27 B */
extern char stock_zui_getter_3c708c_2[]; /* 0x25df15 name-low, 27 B */
extern char stock_zui_callback_3c4784_14[]; /* 0x25df30 name-low, 58 B */
extern char stock_zui_callback_3c4784_13[]; /* 0x25df7d name-low, 60 B */
extern char stock_zui_getter_3c4784_17[]; /* 0x25dfcc name-low, 27 B */
extern char stock_zui_getter_3c4784_19[]; /* 0x25dfe7 name-low, 27 B */
extern char stock_zui_getter_3c4784_20[]; /* 0x25e002 name-low, 27 B */
extern char stock_zui_getter_3c4784_25[]; /* 0x25e01d name-low, 27 B */
extern char stock_zui_getter_3c4784_24[]; /* 0x25e038 name-low, 27 B */
extern char stock_zui_getter_3c4784_22[]; /* 0x25e053 name-low, 27 B */
extern char stock_zui_getter_3c4784_23[]; /* 0x25e06e name-low, 27 B */
extern char stock_zui_getter_3c4784_21[]; /* 0x25e089 name-low, 27 B */
extern char stock_zui_getter_3c4784_9[]; /* 0x25e0de name-low, 27 B */
extern char stock_zui_getter_3c4784_18[]; /* 0x25e117 name-low, 27 B */
extern char stock_zui_getter_3c4130_0[]; /* 0x25e132 name-low, 27 B */
extern char stock_zui_getter_3c4d2c_4[]; /* 0x25e14d name-low, 27 B */
extern char stock_zui_getter_3c4d2c_2[]; /* 0x25e168 name-low, 27 B */
extern char stock_zui_getter_3c4d2c_3[]; /* 0x25e183 name-low, 27 B */
extern char stock_zui_getter_3c4d2c_0[]; /* 0x25e19e name-low, 27 B */
extern char stock_zui_getter_3c4d2c_1[]; /* 0x25e1b9 name-low, 27 B */
extern char stock_zui_getter_3c4c80_3[]; /* 0x25e1d4 name-low, 27 B */
extern char stock_zui_getter_3c4c80_4[]; /* 0x25e1ef name-low, 27 B */
extern char stock_zui_getter_3c4e4c_0[]; /* 0x25e20a name-low, 27 B */
extern char stock_zui_callback_3c4c80_6[]; /* 0x25e225 name-low, 44 B */
extern char stock_zui_getter_3c73bc_0[]; /* 0x25e264 name-low, 27 B */
extern char stock_zui_getter_3c7444_0[]; /* 0x25e27f name-low, 27 B */
extern char stock_zui_getter_3c5008_2[]; /* 0x25e29a name-low, 27 B */
extern char stock_zui_getter_3c4e4c_1[]; /* 0x25e2b5 name-low, 27 B */
extern char stock_zui_getter_3c4e4c_2[]; /* 0x25e2d0 name-low, 27 B */
extern char stock_zui_callback_3c4e4c_10[]; /* 0x25e2eb name-low, 61 B */
extern char stock_zui_getter_3c520c_1[]; /* 0x25e33b name-low, 27 B */
extern char stock_zui_getter_3c5128_0[]; /* 0x25e356 name-low, 27 B */
extern char stock_zui_getter_3c517c_1[]; /* 0x25e371 name-low, 27 B */
extern char stock_zui_getter_3c50c8_0[]; /* 0x25e38c name-low, 27 B */
extern char stock_zui_getter_3c5008_0[]; /* 0x25e3a7 name-low, 27 B */
extern char stock_zui_callback_3c4e4c_14[]; /* 0x25e3c2 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_15[]; /* 0x25e3f5 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_17[]; /* 0x25e428 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_16[]; /* 0x25e45b name-low, 24 B */
extern char stock_zui_callback_3c4e4c_18[]; /* 0x25e48e name-low, 24 B */
extern char stock_zui_callback_3c4e4c_19[]; /* 0x25e4c1 name-low, 30 B */
extern char stock_zui_callback_3c4e4c_20[]; /* 0x25e515 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_5[]; /* 0x25e623 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_6[]; /* 0x25e656 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_3[]; /* 0x25e689 name-low, 24 B */
extern char stock_zui_callback_3c4e4c_4[]; /* 0x25e6bc name-low, 24 B */
extern char stock_zui_callback_3c4e4c_7[]; /* 0x25e6ef name-low, 24 B */
extern char stock_zui_callback_3c4e4c_8[]; /* 0x25e722 name-low, 24 B */
extern char stock_zui_getter_3c520c_20[]; /* 0x25e755 name-low, 10 B */
extern char stock_zui_getter_3c520c_2[]; /* 0x25e75f name-low, 10 B */
extern char stock_zui_getter_3c520c_4[]; /* 0x25e769 name-low, 10 B */
extern char stock_zui_getter_3c520c_5[]; /* 0x25e773 name-low, 10 B */
extern char stock_zui_getter_3c520c_3[]; /* 0x25e77d name-low, 10 B */
extern char stock_zui_callback_3c520c_16[]; /* 0x25e787 name-low, 56 B */
extern char stock_zui_getter_3c53c4_0[]; /* 0x25e7f1 name-low, 10 B */
extern char stock_zui_callback_3c520c_17[]; /* 0x25e7fb name-low, 28 B */
extern char stock_zui_getter_3c520c_7[]; /* 0x25e821 name-low, 10 B */
extern char stock_zui_getter_3c520c_8[]; /* 0x25e82b name-low, 10 B */
extern char stock_zui_getter_3c5424_0[]; /* 0x25e835 name-low, 10 B */
extern char stock_zui_getter_3c5544_0[]; /* 0x25e83f name-low, 10 B */
extern char stock_zui_getter_3c5484_0[]; /* 0x25e849 name-low, 10 B */
extern char stock_zui_getter_3c520c_10[]; /* 0x25e853 name-low, 10 B */
extern char stock_zui_getter_3c520c_11[]; /* 0x25e85d name-low, 10 B */
extern char stock_zui_callback_3c520c_18[]; /* 0x25e867 name-low, 35 B */
extern char stock_zui_getter_3c54e4_0[]; /* 0x25e894 name-low, 10 B */
extern char stock_zui_getter_3c520c_13[]; /* 0x25e89e name-low, 10 B */
extern char stock_zui_getter_3c520c_14[]; /* 0x25e8a8 name-low, 10 B */
extern char stock_zui_callback_3c520c_19[]; /* 0x25e8b2 name-low, 28 B */
extern char stock_zui_getter_3c5efc_0[]; /* 0x25e8d8 name-low, 27 B */
extern char stock_zui_getter_3c5f5c_0[]; /* 0x25e8f3 name-low, 27 B */
extern char stock_zui_getter_3c601c_0[]; /* 0x25e90e name-low, 27 B */
extern char stock_zui_getter_3c5fbc_0[]; /* 0x25e929 name-low, 27 B */
extern char stock_zui_getter_3c5da0_8[]; /* 0x25e944 name-low, 10 B */
extern char stock_zui_getter_3c5da0_4[]; /* 0x25e94e name-low, 27 B */
extern char stock_zui_getter_3c5da0_5[]; /* 0x25e969 name-low, 27 B */
extern char stock_zui_callback_3c5da0_11[]; /* 0x25e984 name-low, 37 B */
extern char stock_zui_callback_3c5da0_12[]; /* 0x25e9bc name-low, 37 B */
extern char stock_zui_getter_3c5da0_13[]; /* 0x25e9f4 name-low, 10 B */
extern char stock_zui_getter_3c607c_0[]; /* 0x25e9fe name-low, 27 B */
extern char stock_zui_getter_3c5da0_1[]; /* 0x25ea19 name-low, 27 B */
extern char stock_zui_getter_3c5da0_2[]; /* 0x25ea34 name-low, 27 B */
extern char stock_zui_getter_3c5da0_15[]; /* 0x25ea4f name-low, 27 B */
extern char stock_zui_callback_3c5da0_10[]; /* 0x25ea6a name-low, 44 B */
extern char stock_zui_getter_3c5b54_5[]; /* 0x25eaa9 name-low, 27 B */
extern char stock_zui_getter_3c5c80_0[]; /* 0x25eac4 name-low, 27 B */
extern char stock_zui_getter_3c5ce0_0[]; /* 0x25eadf name-low, 27 B */
extern char stock_zui_getter_3c5d40_0[]; /* 0x25eafa name-low, 27 B */
extern char stock_zui_getter_3c5c20_0[]; /* 0x25eb15 name-low, 27 B */
extern char stock_zui_getter_3c5da0_0[]; /* 0x25eb30 name-low, 27 B */
extern char stock_zui_callback_3c5da0_14[]; /* 0x25eb4b name-low, 4 B */
extern char stock_zui_getter_3c5b54_0[]; /* 0x25eb4f name-low, 27 B */
extern char stock_zui_getter_3c5b54_1[]; /* 0x25eb6a name-low, 27 B */
extern char stock_zui_callback_3c5b54_4[]; /* 0x25eb85 name-low, 37 B */
extern char stock_zui_getter_3c5a84_1[]; /* 0x25ebbd name-low, 10 B */
extern char stock_zui_getter_3c5a84_2[]; /* 0x25ebc7 name-low, 10 B */
extern char stock_zui_getter_3c5a84_3[]; /* 0x25ebd1 name-low, 10 B */
extern char stock_zui_getter_3c5a84_4[]; /* 0x25ebdb name-low, 10 B */
extern char stock_zui_getter_3c5a84_8[]; /* 0x25ebe5 name-low, 10 B */
extern char stock_zui_getter_3c5a84_5[]; /* 0x25ebef name-low, 10 B */
extern char stock_zui_getter_3c5a84_6[]; /* 0x25ebf9 name-low, 10 B */
extern char stock_zui_getter_3c5a84_7[]; /* 0x25ec03 name-low, 10 B */
extern char stock_zui_getter_3c5b54_3[]; /* 0x25ec0d name-low, 27 B */
extern char stock_zui_getter_3c5948_3[]; /* 0x25ec28 name-low, 27 B */
extern char stock_zui_getter_3c5948_4[]; /* 0x25ec43 name-low, 27 B */
extern char stock_zui_getter_3c5948_7[]; /* 0x25ec5e name-low, 27 B */
extern char stock_zui_callback_3c5948_6[]; /* 0x25ec79 name-low, 44 B */
extern char stock_zui_getter_3c5a84_0[]; /* 0x25ecb8 name-low, 27 B */
extern char stock_zui_getter_3c5a24_0[]; /* 0x25ecd3 name-low, 27 B */
extern char stock_zui_getter_3c5948_0[]; /* 0x25ecee name-low, 27 B */
extern char stock_zui_getter_3c5948_1[]; /* 0x25ed09 name-low, 27 B */
extern char stock_zui_getter_3c5544_2[]; /* 0x25ed24 name-low, 27 B */
extern char stock_zui_getter_3c5544_3[]; /* 0x25ed3f name-low, 27 B */
extern char stock_zui_getter_3c5760_1[]; /* 0x25ed5a name-low, 27 B */
extern char stock_zui_getter_3c57c0_1[]; /* 0x25ed75 name-low, 27 B */
extern char stock_zui_getter_3c5544_18[]; /* 0x25ed90 name-low, 27 B */
extern char stock_zui_getter_3c5544_17[]; /* 0x25edab name-low, 27 B */
extern char stock_zui_getter_3c5544_19[]; /* 0x25edc6 name-low, 27 B */
extern char stock_zui_getter_3c5544_20[]; /* 0x25ede1 name-low, 27 B */
extern char stock_zui_getter_3c5544_15[]; /* 0x25edfc name-low, 27 B */
extern char stock_zui_getter_3c5544_14[]; /* 0x25ee17 name-low, 27 B */
extern char stock_zui_getter_3c5880_1[]; /* 0x25ee32 name-low, 27 B */
extern char stock_zui_getter_3c5880_3[]; /* 0x25ee4d name-low, 27 B */
extern char stock_zui_callback_3c5544_27[]; /* 0x25ee68 name-low, 37 B */
extern char stock_zui_callback_3c5544_33[]; /* 0x25eeb3 name-low, 19 B */
extern char stock_zui_callback_3c5544_31[]; /* 0x25ef1f name-low, 19 B */
extern char stock_zui_getter_3c5820_1[]; /* 0x25ef5f name-low, 27 B */
extern char stock_zui_getter_3c5544_23[]; /* 0x25ef7a name-low, 27 B */
extern char stock_zui_getter_3c5544_25[]; /* 0x25ef95 name-low, 27 B */
extern char stock_zui_getter_3c5544_36[]; /* 0x25eff3 name-low, 27 B */
extern char stock_zui_getter_3c5544_1[]; /* 0x25f00e name-low, 27 B */
extern char stock_zui_getter_3c5700_1[]; /* 0x25f029 name-low, 27 B */
extern char stock_zui_getter_3c5544_6[]; /* 0x25f044 name-low, 27 B */
extern char stock_zui_getter_3c5544_8[]; /* 0x25f05f name-low, 27 B */
extern char stock_zui_getter_3c5544_10[]; /* 0x25f07a name-low, 27 B */
extern char stock_zui_getter_3c5544_12[]; /* 0x25f095 name-low, 27 B */
extern char stock_zui_getter_3c6194_20[]; /* 0x25f124 name-low, 27 B */
extern char stock_zui_getter_3c62f8_0[]; /* 0x25f13f name-low, 27 B */
extern char stock_zui_getter_3c6358_0[]; /* 0x25f15a name-low, 27 B */
extern char stock_zui_getter_3c607c_3[]; /* 0x25f283 name-low, 27 B */
extern char stock_zui_getter_3c607c_5[]; /* 0x25f29e name-low, 27 B */
extern char stock_zui_getter_3c607c_4[]; /* 0x25f2b9 name-low, 27 B */
extern char stock_zui_callback_3c6194_3[]; /* 0x25f2d4 name-low, 60 B */
extern char stock_zui_callback_3c6194_2[]; /* 0x25f380 name-low, 60 B */
extern char stock_zui_callback_3c6194_1[]; /* 0x25f42c name-low, 60 B */
extern char stock_zui_getter_3c68c8_0[]; /* 0x25f4d8 name-low, 27 B */
extern char stock_zui_getter_3c68c8_1[]; /* 0x25f4f3 name-low, 27 B */
extern char stock_zui_getter_3c68c8_2[]; /* 0x25f50e name-low, 27 B */
extern char stock_zui_getter_3c68c8_3[]; /* 0x25f529 name-low, 27 B */
extern char stock_zui_getter_3c68c8_4[]; /* 0x25f544 name-low, 27 B */
extern char stock_zui_getter_3c68c8_5[]; /* 0x25f55f name-low, 27 B */
extern char stock_zui_getter_3c664c_3[]; /* 0x25f57a name-low, 27 B */
extern char stock_zui_getter_3c67f0_0[]; /* 0x25f595 name-low, 27 B */
extern char stock_zui_getter_3c68c8_6[]; /* 0x25f5b0 name-low, 27 B */
extern char stock_zui_getter_3c6be0_0[]; /* 0x25f5cb name-low, 27 B */
extern char stock_zui_getter_3c664c_0[]; /* 0x25f5e6 name-low, 27 B */
extern char stock_zui_getter_3c664c_1[]; /* 0x25f601 name-low, 27 B */
extern char stock_zui_getter_3c664c_2[]; /* 0x25f61c name-low, 27 B */
extern char stock_zui_getter_3c6cac_0[]; /* 0x25f637 name-low, 27 B */
extern char stock_zui_callback_3c6450_5[]; /* 0x25f652 name-low, 24 B */
extern char stock_zui_callback_3c6450_4[]; /* 0x25f685 name-low, 24 B */
extern char stock_zui_callback_3c6450_3[]; /* 0x25f6b8 name-low, 24 B */
extern char stock_zui_callback_3c6450_2[]; /* 0x25f6eb name-low, 24 B */
extern char stock_zui_callback_3c6450_1[]; /* 0x25f71e name-low, 24 B */
extern char stock_zui_callback_3c6450_0[]; /* 0x25f751 name-low, 24 B */
extern char stock_zui_getter_3c6588_5[]; /* 0x25f784 name-low, 27 B */
extern char stock_zui_getter_3c6588_0[]; /* 0x25f79f name-low, 27 B */
extern char stock_zui_getter_3c6588_1[]; /* 0x25f7ba name-low, 27 B */
extern char stock_zui_getter_3c6588_2[]; /* 0x25f7d5 name-low, 27 B */
extern char stock_zui_getter_3c6588_3[]; /* 0x25f7f0 name-low, 27 B */
extern char stock_zui_getter_3c6cac_17[]; /* 0x25f80b name-low, 27 B */
extern char stock_zui_getter_3c6cac_19[]; /* 0x25f826 name-low, 27 B */
extern char stock_zui_getter_3c6cac_21[]; /* 0x25f841 name-low, 27 B */
extern char stock_zui_getter_3c6ffc_0[]; /* 0x25f85c name-low, 27 B */
extern char stock_zui_getter_3c6ffc_1[]; /* 0x25f877 name-low, 27 B */
extern char stock_zui_getter_3c6ffc_2[]; /* 0x25f892 name-low, 27 B */
extern char stock_zui_getter_3c6dc8_0[]; /* 0x25f8ad name-low, 27 B */
extern char stock_zui_getter_3c6dc8_1[]; /* 0x25f8c8 name-low, 27 B */
extern char stock_zui_getter_3c6dc8_2[]; /* 0x25f8e3 name-low, 27 B */
extern char stock_zui_getter_3c6e58_0[]; /* 0x25f8fe name-low, 27 B */
extern char stock_zui_getter_3c6e58_1[]; /* 0x25f919 name-low, 27 B */
extern char stock_zui_getter_3c6e58_2[]; /* 0x25f934 name-low, 27 B */
extern char stock_zui_callback_3c6ee8_0[]; /* 0x25f94f name-low, 37 B */
extern char stock_zui_callback_3c6ee8_1[]; /* 0x25f987 name-low, 39 B */
extern char stock_zui_callback_3c6ee8_2[]; /* 0x25f9ae name-low, 39 B */
extern char stock_zui_callback_3c6ee8_3[]; /* 0x25f9d5 name-low, 39 B */
extern char stock_zui_getter_3c6f84_0[]; /* 0x25f9fc name-low, 27 B */
extern char stock_zui_getter_3c71ac_0[]; /* 0x25fa17 name-low, 27 B */
extern char stock_zui_getter_3c71ac_1[]; /* 0x25fa32 name-low, 27 B */
extern char stock_zui_getter_3c7d08_4[]; /* 0x25fa4d name-low, 27 B */
extern char stock_zui_getter_3c7d08_3[]; /* 0x25fa68 name-low, 27 B */
extern char stock_zui_getter_3c7d08_2[]; /* 0x25fa83 name-low, 10 B */
extern char stock_zui_getter_3c7d08_1[]; /* 0x25fa8d name-low, 10 B */
extern char stock_zui_getter_3c7d08_0[]; /* 0x25fa97 name-low, 10 B */
extern char stock_zui_getter_3c6194_13[]; /* 0x25faa1 name-low, 10 B */
extern char stock_zui_getter_3c6194_14[]; /* 0x25faab name-low, 10 B */
extern char stock_zui_getter_3c6194_15[]; /* 0x25fab5 name-low, 10 B */
extern char stock_zui_getter_3c6194_16[]; /* 0x25fabf name-low, 10 B */
extern char stock_zui_getter_3c6194_17[]; /* 0x25fac9 name-low, 10 B */
extern char stock_zui_getter_3c6194_18[]; /* 0x25fad3 name-low, 10 B */
extern char stock_zui_getter_3c6194_4[]; /* 0x25fadd name-low, 10 B */
extern char stock_zui_getter_3c6194_5[]; /* 0x25fae7 name-low, 10 B */
extern char stock_zui_getter_3c6194_6[]; /* 0x25faf1 name-low, 10 B */
extern char stock_zui_getter_3c6194_7[]; /* 0x25fafb name-low, 10 B */
extern char stock_zui_getter_3c6194_8[]; /* 0x25fb05 name-low, 10 B */
extern char stock_zui_getter_3c6194_9[]; /* 0x25fb0f name-low, 10 B */
extern char stock_zui_getter_3c6194_10[]; /* 0x25fb19 name-low, 10 B */
extern char stock_zui_getter_3c6194_11[]; /* 0x25fb23 name-low, 10 B */
extern char stock_stub_return0_panel_restart[]; /* 0x25fbff name-low, 4 B */
extern char stock_osd_glyph_blank_columns[]; /* 0x25fddc name-medium, 103 B */
extern char stock_osd_str_append_number[]; /* 0x25fe65 name-low, 188 B */
extern char stock_osd_str_append_glyph[]; /* 0x25ff21 name-low, 85 B */
extern char stock_osd_format_resolution[]; /* 0x25ff76 name-medium, 220 B */
extern char stock_osd_format_scan_lines[]; /* 0x260052 name-medium, 170 B */
extern char stock_osd_render_ascii[]; /* 0x2600fc name-medium, 240 B */
extern char stock_osd_draw_resolution_field[]; /* 0x2601ec name-medium, 673 B */
extern char stock_font_ram_set_write_address[]; /* 0x2604e1 name-medium, 234 B */
extern char stock_osd_font_cell_loop_27x[]; /* 0x260780 name-none, 602 B */
extern char stock_service_fields_ceb_cec_default_save[]; /* 0x2616c5 name-low, 22 B */
extern char stock_zui_getter_3de0d8_2[]; /* 0x261757 name-low, 10 B */
extern char stock_zui_getter_3de198_0[]; /* 0x261761 name-low, 10 B */
extern char stock_zui_getter_3de1f8_0[]; /* 0x26176b name-low, 10 B */
extern char stock_zui_getter_3ddff0_4[]; /* 0x261775 name-low, 10 B */
extern char stock_zui_getter_3ddff0_5[]; /* 0x26177f name-low, 10 B */
extern char stock_zui_getter_3ddff0_6[]; /* 0x261789 name-low, 10 B */
extern char stock_zui_getter_3ddff0_7[]; /* 0x261793 name-low, 10 B */
extern char stock_zui_getter_3ddff0_8[]; /* 0x26179d name-low, 10 B */
extern char stock_zui_getter_3ddff0_9[]; /* 0x2617a7 name-low, 10 B */
extern char stock_zui_getter_3de7f8_0[]; /* 0x2617b1 name-low, 10 B */
extern char stock_zui_getter_3de858_0[]; /* 0x2617bb name-low, 10 B */
extern char stock_zui_getter_3de8b8_0[]; /* 0x2617c5 name-low, 10 B */
extern char stock_zui_getter_3de918_0[]; /* 0x2617cf name-low, 10 B */
extern char stock_zui_getter_3de978_0[]; /* 0x2617d9 name-low, 10 B */
extern char stock_zui_callback_3ddff0_0[]; /* 0x2617e3 name-low, 28 B */
extern char stock_zui_getter_3ddff0_1[]; /* 0x261809 name-low, 10 B */
extern char stock_zui_getter_3de9d8_0[]; /* 0x261813 name-low, 10 B */
extern char stock_zui_callback_3ddff0_2[]; /* 0x26181d name-low, 28 B */
extern char stock_zui_getter_3dea38_1[]; /* 0x261843 name-low, 10 B */
extern char stock_zui_getter_3de0d8_1[]; /* 0x26184d name-low, 10 B */
extern char stock_zui_getter_3ddff0_3[]; /* 0x261857 name-low, 10 B */
extern char stock_zui_getter_3de0d8_0[]; /* 0x261861 name-low, 10 B */
extern char stock_zui_getter_3dea38_0[]; /* 0x26186b name-low, 10 B */
extern char stock_sub_window_width_by_size[]; /* 0x261875 name-low, 37 B */
extern char stock_sub_window_height_by_size[]; /* 0x26189a name-low, 37 B */
extern char stock_aspect_fit_window[]; /* 0x2618bf name-low, 211 B */
extern char stock_hdmi_avi_content_type_get[]; /* 0x261a04 name-low, 159 B */
extern char stock_input_use_mode_table_size[]; /* 0x261aa3 name-medium, 206 B */
extern char stock_display_layout_apply[]; /* 0x261b71 name-medium, 1152 B */
extern char stock_window_move_rect[]; /* 0x261ff1 name-low, 211 B */
extern char stock_window_bounce_step[]; /* 0x2620c4 name-medium, 224 B */
extern char stock_window_set_source_rect[]; /* 0x2621a4 name-low, 237 B */
extern char stock_display_layout_boot_init[]; /* 0x262291 name-medium, 133 B */
extern char stock_windows_check_format_change[]; /* 0x262316 name-medium, 297 B */
extern char stock_window_input_source_change_apply[]; /* 0x262451 name-medium, 1768 B */
extern char stock_window_reapply_picture[]; /* 0x262b39 name-medium, 478 B */
extern char stock_window_shrink_rect_percent[]; /* 0x262d17 name-medium, 178 B */
extern char stock_window_rect_aspect_fit_apply[]; /* 0x262dc9 name-medium, 436 B */
extern char stock_window_select_color_format[]; /* 0x262f7d name-medium, 675 B */
extern char stock_window_picture_setup_apply[]; /* 0x26323c name-medium, 238 B */
extern char stock_append_crc32_be_0x414[]; /* 0x263449 name-medium, 71 B */
extern char stock_window_signal_wait_count_choose[]; /* 0x263627 name-medium, 633 B */
extern char stock_init_input_signal_timeouts[]; /* 0x2638a0 name-medium, 197 B */
extern char stock_saturation_rescale_to_0_100[]; /* 0x2641f6 name-low, 135 B */
extern char stock_per_second_housekeeping[]; /* 0x26438b name-medium, 1917 B */
extern char stock_power_led_update[]; /* 0x264b08 name-low, 44 B */
extern char stock_settings_sanitize_clamp[]; /* 0x264c1b name-medium, 3555 B */
extern char stock_save_settings_c3b_and_flags[]; /* 0x265ae0 name-low, 714 B */
extern char stock_save_all_settings[]; /* 0x265daa name-low, 22 B */
extern char stock_default_option_flags[]; /* 0x265dcf name-medium, 702 B */
extern char stock_eeprom_is_initialised[]; /* 0x26608d name-medium, 40 B */
extern char stock_load_settings_c3b_and_flags[]; /* 0x2660d8 name-medium, 714 B */
extern char stock_default_block_17eb_init[]; /* 0x2663ad name-low, 63 B */
extern char stock_default_contrast_init[]; /* 0x2663ec name-low, 76 B */
extern char stock_default_picture_records_init[]; /* 0x266438 name-low, 78 B */
extern char stock_default_settings_block_init[]; /* 0x266486 name-medium, 23 B */
extern char stock_settings_boot_load[]; /* 0x2664b4 name-medium, 513 B */
extern char stock_step_wrap_u16[]; /* 0x266b3e name-low, 52 B */
extern char stock_window_signal_ready[]; /* 0x266bb5 name-low, 78 B */
extern char stock_osd_color_gain_getters_switch[]; /* 0x266c03 name-none, 1417 B */
extern char stock_windows_any_signal_flag_c[]; /* 0x26718c name-low, 88 B */
extern char stock_window_pair_source_flags_pack[]; /* 0x2671e4 name-low, 178 B */
extern char stock_zui_callback_3c76b4_1[]; /* 0x267307 name-low, 27 B */
extern char stock_zui_callback_3c7788_0[]; /* 0x26734a name-low, 21 B */
extern char stock_osd_get_contrast[]; /* 0x267386 name-medium, 271 B */
extern char stock_get_g3bfd70_field_c7b[]; /* 0x2674d4 name-low, 14 B */
extern char stock_osd_get_timer_percent[]; /* 0x2674e2 name-medium, 33 B */
extern char stock_zui_callback_3c5b54_2[]; /* 0x267503 name-low, 33 B */
extern char stock_osd_get_gain_b_percent[]; /* 0x267524 name-medium, 83 B */
extern char stock_custom_color_gain_g_percent_get[]; /* 0x267577 name-low, 83 B */
extern char stock_osd_get_saturation_active[]; /* 0x2676a8 name-medium, 84 B */
extern char stock_osd_mode_group_flag[]; /* 0x2676fc name-medium, 30 B */
extern char stock_zui_callback_3c5a84_9[]; /* 0x26771a name-low, 14 B */
extern char stock_zui_callback_3c5da0_6[]; /* 0x267728 name-low, 33 B */
extern char stock_zui_callback_3c5da0_3[]; /* 0x267749 name-low, 23 B */
extern char stock_zui_callback_3c4e4c_21[]; /* 0x267760 name-low, 10 B */
extern char stock_current_profile_byte0[]; /* 0x2677e1 name-medium, 41 B */
extern char stock_is_preset_color_space_cal[]; /* 0x2678a8 name-low, 158 B */
extern char stock_brightness_current_in_cal_modes[]; /* 0x267946 name-medium, 46 B */
extern char stock_is_preset_color_space_dci_p3[]; /* 0x267974 name-low, 115 B */
extern char stock_is_preset_color_space_rec2020[]; /* 0x2679e7 name-low, 115 B */
extern char stock_effective_brightness[]; /* 0x267a5a name-medium, 319 B */
extern char stock_is_preset_colorspace_index3[]; /* 0x267b99 name-low, 115 B */
extern char stock_zui_callback_3c520c_6[]; /* 0x267c0c name-low, 10 B */
extern char stock_uniformity_flag_for_preset[]; /* 0x267c16 name-medium, 504 B */
extern char stock_zui_callback_3c520c_15[]; /* 0x267e0e name-low, 33 B */
extern char stock_all_windows_have_signal[]; /* 0x267e2f name-medium, 411 B */
extern char stock_zui_callback_3c5da0_7[]; /* 0x267fca name-low, 33 B */
extern char stock_zui_callback_3c5da0_9[]; /* 0x267feb name-low, 4 B */
extern char stock_zui_callback_3c73bc_1[]; /* 0x267fef name-low, 14 B */
extern char stock_zui_callback_3c4c80_5[]; /* 0x267ffd name-low, 23 B */
extern char stock_zui_callback_3c520c_12[]; /* 0x268014 name-low, 17 B */
extern char stock_osd_get_sharpness_percent[]; /* 0x268025 name-medium, 351 B */
extern char stock_zui_callback_3c607c_6[]; /* 0x2681bf name-low, 14 B */
extern char stock_zui_callback_3c6140_0[]; /* 0x2681cd name-low, 14 B */
extern char stock_zui_callback_3c6194_0[]; /* 0x2681db name-low, 14 B */
extern char stock_zui_callback_3c6194_12[]; /* 0x2681e9 name-low, 22 B */
extern char stock_zui_callback_3c6194_19[]; /* 0x268229 name-low, 22 B */
extern char stock_osd_get_color_temp_percent[]; /* 0x268269 name-medium, 42 B */
extern char stock_zui_callback_3c4e4c_9[]; /* 0x268293 name-low, 10 B */
extern char stock_osd_get_contrast_sub[]; /* 0x26829d name-medium, 246 B */
extern char stock_zui_callback_3c5544_21[]; /* 0x268393 name-low, 14 B */
extern char stock_zui_callback_3c5544_16[]; /* 0x2683a1 name-low, 14 B */
extern char stock_zui_callback_3c5544_4[]; /* 0x2683af name-low, 14 B */
extern char stock_zui_callback_3c5544_13[]; /* 0x2683bd name-low, 36 B */
extern char stock_zui_callback_3c5544_26[]; /* 0x2683e5 name-low, 14 B */
extern char stock_zui_callback_3c5948_5[]; /* 0x2683f3 name-low, 23 B */
extern char stock_zui_callback_3c5948_2[]; /* 0x26840a name-low, 23 B */
extern char stock_zui_callback_3c520c_9[]; /* 0x268421 name-low, 22 B */
extern char stock_zui_callback_3c6588_6[]; /* 0x268437 name-low, 25 B */
extern char stock_zui_callback_3c6588_4[]; /* 0x26846f name-low, 14 B */
extern char stock_clamp_100_else_15[]; /* 0x2686b6 name-low, 8 B */
extern char stock_osd_custom_offset_g_step[]; /* 0x268b3f name-medium, 507 B */
extern char stock_six_axis_saturation_apply[]; /* 0x268ed0 name-low, 452 B */
extern char stock_six_axis_hue_apply[]; /* 0x26998e name-low, 506 B */
extern char stock_pip_edid_bank_and_replug[]; /* 0x26af6b name-low, 466 B */
extern char stock_apply_multiwindow_mode[]; /* 0x26b13d name-medium, 539 B */
extern char stock_vcp_apply_multiwindow_mode[]; /* 0x26b358 name-medium, 237 B */
extern char stock_pip_video_swap[]; /* 0x26b445 name-medium, 132 B */
extern char stock_pip_vertical_position_percent[]; /* 0x26b57b name-medium, 66 B */
extern char stock_pip_horizontal_position_percent[]; /* 0x26b5bd name-medium, 75 B */
extern char stock_pip_size_apply[]; /* 0x26b777 name-medium, 405 B */
extern char stock_osd_step_sub_window_contrast[]; /* 0x26b90c name-medium, 547 B */
extern char stock_osd_contrast_step[]; /* 0x26bb2f name-medium, 524 B */
extern char stock_reset_pip_defaults[]; /* 0x26be87 name-medium, 111 B */
extern char stock_save_settings_and_mark[]; /* 0x26bef6 name-medium, 26 B */
extern char stock_sharpness_apply[]; /* 0x26c450 name-medium, 573 B */
extern char stock_sharpness_apply_all_windows[]; /* 0x26c68d name-low, 125 B */
extern char stock_osd_sharpness_step[]; /* 0x26c70a name-medium, 739 B */
extern char stock_smart_hdr_apply[]; /* 0x26cb7f name-medium, 538 B */
extern char stock_smart_hdr_set_onoff[]; /* 0x26cd99 name-medium, 121 B */
extern char stock_response_time_apply[]; /* 0x26ce12 name-medium, 111 B */
extern char stock_osd_display_reset_and_save[]; /* 0x26d1ce name-medium, 287 B */
extern char stock_osd_brightness_cal_apply_a[]; /* 0x26d2ed name-none, 680 B */
extern char stock_osd_brightness_step_apply[]; /* 0x26d93e name-medium, 654 B */
extern char stock_reconfigure_main_window[]; /* 0x26dbcc name-medium, 73 B */
extern char stock_osd_apply_after_picture_change[]; /* 0x26dc90 name-none, 791 B */
extern char stock_preset_uses_yuv_colour_controls[]; /* 0x26dfa7 name-low, 241 B */
extern char stock_osd_custom_gain_r_step[]; /* 0x26e098 name-medium, 479 B */
extern char stock_osd_custom_gain_g_step[]; /* 0x26e277 name-medium, 479 B */
extern char stock_osd_custom_gain_b_step[]; /* 0x26e456 name-medium, 479 B */
extern char stock_preset_1d_table_load[]; /* 0x26e635 name-medium, 309 B */
extern char stock_preset_six_axis_load[]; /* 0x26e76a name-medium, 155 B */
extern char stock_preset_apply[]; /* 0x26e805 name-low, 4283 B */
extern char stock_preset_apply_all_windows[]; /* 0x26fb8f name-low, 123 B */
extern char stock_reset_other_defaults[]; /* 0x2700e6 name-medium, 152 B */
extern char stock_color_settings_reset[]; /* 0x270231 name-low, 2401 B */
extern char stock_factory_reset_user_settings[]; /* 0x270b92 name-low, 1508 B */
extern char stock_osd_saturation_step[]; /* 0x271176 name-medium, 691 B */
extern char stock_osd_hue_step[]; /* 0x271429 name-medium, 676 B */
extern char stock_soft_power_off[]; /* 0x2716f3 name-medium, 423 B */
extern char stock_ascii_digit_value[]; /* 0x2722d8 name-low, 14 B */
extern char stock_copy_preset_gain_to_custom[]; /* 0x2722e6 name-medium, 742 B */
extern char stock_set_usb_input_a[]; /* 0x2725cc name-medium, 40 B */
extern char stock_preset_reapply_all_unless_smart_hdr[]; /* 0x27261c name-medium, 75 B */
extern char stock_vendor_scaler_reg_read8[]; /* 0x272667 name-low, 93 B */
extern char stock_vendor_reg_write[]; /* 0x2726c4 name-low, 171 B */
extern char stock_ddc_vendor_backlight_testpattern_cmds[]; /* 0x27276f name-medium, 1761 B */
extern char stock_ddc_vendor_type_router[]; /* 0x272e50 name-low, 157 B */
extern char stock_ddc_dc_frame_dispatch[]; /* 0x272eed name-medium, 21221 B */
extern char stock_ddc_ci_command_dispatch[]; /* 0x2781d2 name-medium, 16305 B */
extern char stock_reset_multiwindow_state[]; /* 0x27c28c name-medium, 38 B */
extern char stock_source_class_flags_ok[]; /* 0x27c346 name-low, 125 B */
extern char stock_usb_select_toggle[]; /* 0x27c3d9 name-low, 84 B */
extern char stock_usb_detect_sample[]; /* 0x27c42d name-medium, 89 B */
extern char stock_update_power_gpio[]; /* 0x27c486 name-medium, 171 B */
extern char stock_usb_upstream_route[]; /* 0x27c67b name-medium, 195 B */
extern char stock_usb_upstream_poll[]; /* 0x27c73e name-medium, 311 B */
extern char stock_usb_switch_command[]; /* 0x27c879 name-low, 68 B */
extern char stock_audio_route_enable[]; /* 0x27c8bd name-medium, 218 B */
extern char stock_osd_window1_state_advance[]; /* 0x27cbf4 name-medium, 593 B */
extern char stock_osd_window_position[]; /* 0x27ce45 name-medium, 781 B */
extern char stock_osd_split_windows_redraw[]; /* 0x27d152 name-medium, 367 B */
extern char stock_menu_window_page_state_build[]; /* 0x27d2c1 name-medium, 1481 B */
extern char stock_window_input_switch_timeout_step[]; /* 0x27dc19 name-none, 478 B */
extern char stock_notify_all_ports_on[]; /* 0x27de38 name-medium, 50 B */
extern char stock_backlight_set_hdr_mode[]; /* 0x27de82 name-medium, 466 B */
extern char stock_backlight_thermal_fallback[]; /* 0x27e054 name-low, 408 B */
extern char stock_hdr_periodic_poster[]; /* 0x27e38f name-medium, 1168 B */
extern char stock_mainloop_picture_usb_tick[]; /* 0x27e81f name-medium, 455 B */
extern char stock_mainloop_state_init[]; /* 0x27e9e6 name-medium, 170 B */
extern char stock_factory_get_model_code[]; /* 0x27ea90 name-medium, 80 B */
extern char stock_factory_get_model_name[]; /* 0x27eae0 name-medium, 68 B */
extern char stock_factory_get_fw_part_string[]; /* 0x27eb24 name-medium, 67 B */
extern char stock_factory_get_build_date[]; /* 0x27eb67 name-medium, 93 B */
extern char stock_c0_cc_field_len[]; /* 0x27ebc4 name-low, 4 B */
extern char stock_model_name_strlen[]; /* 0x27ebc8 name-medium, 58 B */
extern char stock_c0_ee_field_len[]; /* 0x27ec02 name-low, 4 B */
extern char stock_c0_de_field_len[]; /* 0x27ec06 name-low, 4 B */
extern char stock_bswap16[]; /* 0x27ec0a name-low, 14 B */
extern char stock_factory_set_usage_time[]; /* 0x27ec18 name-low, 93 B */
extern char stock_factory_get_usage_time[]; /* 0x27ec75 name-medium, 109 B */
extern char stock_edid_program_hw_allowed[]; /* 0x27ed02 name-medium, 29 B */
extern char stock_edid_slot_is_programmable[]; /* 0x27ed1f name-low, 24 B */
extern char stock_edid_total_programmable_blocks[]; /* 0x27ed37 name-low, 74 B */
extern char stock_edid_programmable_len_x2[]; /* 0x27ed81 name-low, 22 B */
extern char stock_edid_eeprom_area_size[]; /* 0x27ede9 name-medium, 99 B */
extern char stock_edid_block_sum16[]; /* 0x27ee4c name-low, 27 B */
extern char stock_edid_set_week_year[]; /* 0x27ee7d name-low, 8 B */
extern char stock_edid_block_checksum_write[]; /* 0x27eecc name-low, 27 B */
extern char stock_edid_already_programmed[]; /* 0x27eee7 name-medium, 16 B */
extern char stock_id_triple_fill_by_kind[]; /* 0x27ef6e name-low, 75 B */
extern char stock_c0_66_service_flag_clear_ff[]; /* 0x27f11a name-low, 24 B */
extern char stock_edid_programmed_flag_clear[]; /* 0x27f14f name-low, 24 B */
extern char stock_c0_88_eeprom_write_0xced[]; /* 0x27f203 name-low, 14 B */
extern char stock_smart_hdr_output_gpio_pwm_control[]; /* 0x27f249 name-medium, 537 B */
extern char stock_i2c_scl_low[]; /* 0x27f462 name-low, 95 B */
extern char stock_i2c_sda_low[]; /* 0x27f583 name-low, 99 B */
extern char stock_ddc_bitbang_release[]; /* 0x27f649 name-medium, 108 B */
extern char stock_edid_slot_bus_release[]; /* 0x27f6b5 name-low, 20 B */
extern char stock_ddc_bus_select[]; /* 0x27f6c9 name-medium, 343 B */
extern char stock_backlight_test_cycle_step[]; /* 0x27f878 name-low, 218 B */
extern char stock_edid_block_sum_and_checksum_ok[]; /* 0x27f988 name-low, 165 B */
extern char stock_edid_slot_serial_patch[]; /* 0x27fa2d name-medium, 143 B */
extern char stock_edid_checksums_read[]; /* 0x27fb66 name-medium, 70 B */
extern char stock_open_language_popup[]; /* 0x27fbc8 name-medium, 54 B */
extern char stock_delay_units_232x4us[]; /* 0x27fdb5 name-low, 59 B */
extern char stock_i2c_bitbang_delay[]; /* 0x27fdf0 name-low, 38 B */
extern char stock_i2c_read_byte[]; /* 0x27fe16 name-low, 132 B */
extern char stock_i2c_wait_ack[]; /* 0x27febc name-low, 73 B */
extern char stock_i2c_write_byte[]; /* 0x27ff05 name-low, 125 B */
extern char stock_i2c_start_write_byte[]; /* 0x27ff82 name-low, 50 B */
extern char stock_i2c_eeprom_set_address[]; /* 0x27ffb4 name-low, 100 B */
extern char stock_edid_slots_program_defaults[]; /* 0x280176 name-medium, 394 B */
extern char stock_i2c_eeprom_read[]; /* 0x280475 name-low, 151 B */
extern char stock_edid_block_read[]; /* 0x28050c name-low, 159 B */
extern char stock_edid_slot_load_validate[]; /* 0x2805ab name-low, 451 B */
extern char stock_edid_ram_buffers_load_all[]; /* 0x28076e name-low, 130 B */
extern char stock_edid_verify_all_slots[]; /* 0x2807f0 name-low, 191 B */
extern char stock_edid_boot_program[]; /* 0x2808dc name-low, 58 B */
extern char stock_factory_backlight_test_mode[]; /* 0x280916 name-medium, 430 B */
extern char stock_backlight_zone_sweep_step[]; /* 0x280ac4 name-medium, 135 B */
extern char stock_factory_rgb_gain_triplets_get_set[]; /* 0x280b4b name-medium, 629 B */
extern char stock_reapply_preset_unless_hdr[]; /* 0x280dc0 name-medium, 68 B */
extern char stock_run_deferred_reset_and_hdr_requests[]; /* 0x280e04 name-medium, 323 B */
extern char stock_factory_luminance_level_access[]; /* 0x280f47 name-low, 1084 B */
extern char stock_ddc_vendor_c6_c8_getset[]; /* 0x2813ec name-medium, 5309 B */
extern char stock_ddc_vendor_c0_command_handler[]; /* 0x2828a9 name-medium, 2337 B */
extern char stock_get_g3bfd70_field_c1a[]; /* 0x2831ca name-low, 14 B */
extern char stock_get_g3bfd70_field_c1b[]; /* 0x2831d8 name-low, 14 B */
extern char stock_get_g3bfd70_field_c1c[]; /* 0x2831e6 name-low, 14 B */
extern char stock_get_g3bfd70_field_c20[]; /* 0x2831f4 name-low, 14 B */
extern char stock_get_g3bfd70_field_c21[]; /* 0x283202 name-low, 14 B */
extern char stock_get_g3bfd70_field_c22[]; /* 0x283210 name-low, 14 B */
extern char stock_get_g3bfd70_field_c17[]; /* 0x28321e name-low, 14 B */
extern char stock_get_g3bfd70_field_c18[]; /* 0x28322c name-low, 14 B */
extern char stock_get_g3bfd70_field_c19[]; /* 0x28323a name-low, 14 B */
extern char stock_get_g3bfd70_field_c23[]; /* 0x283248 name-low, 14 B */
extern char stock_get_g3bfd70_field_c24[]; /* 0x283256 name-low, 14 B */
extern char stock_get_g3bfd70_field_c25[]; /* 0x283264 name-low, 14 B */
extern char stock_get_g3bfd70_field_c1d[]; /* 0x283272 name-low, 14 B */
extern char stock_get_g3bfd70_field_c1e[]; /* 0x283280 name-low, 14 B */
extern char stock_get_g3bfd70_field_c1f[]; /* 0x28328e name-low, 14 B */
extern char stock_get_g3bfd70_field_c14[]; /* 0x28329c name-low, 14 B */
extern char stock_get_g3bfd70_field_c15[]; /* 0x2832aa name-low, 14 B */
extern char stock_get_g3bfd70_field_c16[]; /* 0x2832b8 name-low, 14 B */
extern char stock_get_g3bfd70_field_c26[]; /* 0x2832c6 name-low, 14 B */
extern char stock_get_g3bfd70_field_c27[]; /* 0x2832d4 name-low, 14 B */
extern char stock_get_g3bfd70_field_c28[]; /* 0x2832e2 name-low, 14 B */
extern char stock_get_g3bfd70_field_c29[]; /* 0x2832f0 name-low, 14 B */
extern char stock_get_g3bfd70_field_c31[]; /* 0x2832fe name-low, 14 B */
extern char stock_get_g3bfd70_field_c2e[]; /* 0x28330c name-low, 14 B */
extern char stock_get_g3bfd70_field_c2f[]; /* 0x28331a name-low, 14 B */
extern char stock_get_g3bfd70_field_c30[]; /* 0x283328 name-low, 14 B */
extern char stock_get_g3bfd70_field_c3a[]; /* 0x283336 name-low, 14 B */
extern char stock_backlight_test_select[]; /* 0x283344 name-medium, 386 B */
extern char stock_burnin_exit_restore_display[]; /* 0x283ba6 name-low, 252 B */
extern char stock_osd_boot_logo_reload[]; /* 0x28442d name-medium, 59 B */
extern char stock_osd_place_testbox[]; /* 0x284636 name-medium, 328 B */
extern char stock_osd_bounce_window[]; /* 0x28477e name-medium, 326 B */
extern char stock_focused_window_has_value_child[]; /* 0x2848c4 name-low, 148 B */
extern char stock_zui_event_loop_step[]; /* 0x284b2c name-medium, 182 B */
extern char stock_zui_class_accepts_message[]; /* 0x284c33 name-medium, 236 B */
extern char stock_osd_app_get_value[]; /* 0x284d5a name-medium, 78 B */
extern char stock_osd_item_mark_dispatch[]; /* 0x284da8 name-medium, 81 B */
extern char stock_osd_app_get_text[]; /* 0x284df9 name-medium, 45 B */
extern char stock_zui_window_class_proc_dispatch[]; /* 0x284f64 name-low, 206 B */
extern char stock_osd_app_show_page[]; /* 0x2851e2 name-medium, 25 B */
extern char stock_font_load_list[]; /* 0x285468 name-medium, 107 B */
extern char stock_font_set_load[]; /* 0x2854d3 name-medium, 44 B */
extern char stock_osd_logo_page_action_exec[]; /* 0x285503 name-low, 93 B */
extern char stock_osd_idle_app_get_value[]; /* 0x2856c9 name-medium, 104 B */
extern char stock_zui_idle_dynamic_list_change_action[]; /* 0x28573d name-medium, 696 B */
extern char stock_osd_hwnd_is_slider_or_popup_choice[]; /* 0x285e20 name-low, 319 B */
extern char stock_osd_id_in_special_set_test[]; /* 0x285f5f name-none, 568 B */
extern char stock_osd_language_fonts_apply[]; /* 0x286197 name-low, 70 B */
extern char stock_osd_show_only_submenu[]; /* 0x2862b3 name-medium, 108 B */
extern char stock_osd_menu_page_show_hide[]; /* 0x2865b2 name-low, 3221 B */
extern char stock_osd_item_state_variant1[]; /* 0x2872db name-low, 1474 B */
extern char stock_osd_colour_theme_table_init[]; /* 0x28789d name-none, 3494 B */
extern char stock_osd_main_menu_dynamic_bitmap[]; /* 0x288643 name-low, 12698 B */
extern char stock_osd_move_successors_by_state[]; /* 0x28b9f4 name-low, 484 B */
extern char stock_osd_dialog_position[]; /* 0x28bcf0 name-low, 619 B */
extern char stock_osd_submenu_show_handler_b[]; /* 0x28bf5b name-low, 1954 B */
extern char stock_osd_submenu_show_handler_a[]; /* 0x28c6fd name-low, 2589 B */
extern char stock_osd_menu_app_show_page[]; /* 0x290aba name-medium, 1164 B */
extern char stock_osd_window_id_to_string_id[]; /* 0x291198 name-medium, 77 B */
extern char stock_osd_page3_action_exec[]; /* 0x291fcc name-low, 64 B */
extern char stock_osd_get_item_string[]; /* 0x292206 name-medium, 835 B */
extern char stock_osd_page4_popup_action_exec[]; /* 0x292549 name-low, 130 B */
extern char stock_osd_app4_show_page[]; /* 0x2927f1 name-medium, 625 B */
extern char stock_stub_return0_osd_type6[]; /* 0x292a66 name-low, 4 B */
extern char stock_factory_menu_action_exec[]; /* 0x292a6a name-low, 2902 B */
extern char stock_osd_text_dispatch_model_strings[]; /* 0x2935c0 name-medium, 714 B */
extern char stock_zui_transition_effect_step[]; /* 0x293aa5 name-medium, 7525 B */
extern char stock_osd_effect_start[]; /* 0x29580a name-medium, 690 B */
extern char stock_osd_gdi_orientation_change[]; /* 0x296742 name-medium, 1334 B */
extern char stock_osd_clear_surface[]; /* 0x296dfc name-low, 112 B */
extern char stock_osd_create_surface[]; /* 0x296e6c name-medium, 181 B */
extern char stock_osd_flip_full[]; /* 0x296f21 name-medium, 343 B */
extern char stock_osd_show_and_sync_buffers[]; /* 0x297078 name-low, 141 B */
extern char stock_osd_blit_dirty_rect[]; /* 0x297105 name-low, 495 B */
extern char stock_osd_gdi_window_create[]; /* 0x29738f name-medium, 1247 B */
extern char stock_osd_surface_state_clear[]; /* 0x29786e name-medium, 32 B */
extern char stock_zui_get_string[]; /* 0x297922 name-medium, 56 B */
extern char stock_zui_get_page_window_table[]; /* 0x297c8a name-medium, 56 B */
extern char stock_zui_get_page_table_67a4[]; /* 0x297cc2 name-medium, 53 B */
extern char stock_zui_get_page_window_count[]; /* 0x297d64 name-medium, 61 B */
extern char stock_zui_set_window_rect[]; /* 0x298049 name-medium, 40 B */
extern char stock_zui_clear_visible_bit[]; /* 0x298071 name-low, 38 B */
extern char stock_zui_post_message[]; /* 0x29856a name-medium, 168 B */
extern char stock_zui_message_route_to_window[]; /* 0x298c67 name-low, 139 B */
extern char stock_zui_ball_progress_win_proc[]; /* 0x299307 name-low, 467 B */
extern char stock_zui_button_click_flash_win_proc[]; /* 0x29950e name-low, 138 B */
extern char stock_zui_count_children_in_range[]; /* 0x299939 name-low, 94 B */
extern char stock_zui_dynamic_list_debug_dump[]; /* 0x299dad name-medium, 1529 B */
extern char stock_zui_punctuated_text_win_proc[]; /* 0x29a5c2 name-low, 207 B */
extern char stock_zui_debug_print_draw_text_width[]; /* 0x29a691 name-medium, 257 B */
extern char stock_zui_text_cursor_follower_proc[]; /* 0x29a792 name-medium, 240 B */
extern char stock_osd_bitmap_blit_scaled_b[]; /* 0x29a93e name-low, 718 B */
extern char stock_zui_set_blink_timer[]; /* 0x29d03d name-low, 110 B */
extern char stock_zui_scrolling_text_win_proc[]; /* 0x29d0ab name-low, 411 B */
extern char stock_zui_percent_bar_win_proc[]; /* 0x29d30f name-low, 434 B */
extern char stock_zui_horizontal_bar_proc[]; /* 0x29d4c1 name-medium, 378 B */
extern char stock_zui_vertical_bar_proc[]; /* 0x29d63b name-low, 418 B */
extern char stock_zui_rotated_window_win_proc[]; /* 0x29d9d8 name-low, 376 B */
extern char stock_soft_timer_counters_clear[]; /* 0x29db50 name-medium, 58 B */
extern char stock_tick_timer_create[]; /* 0x29de99 name-medium, 26 B */
extern char stock_irq_handlers_register_boot[]; /* 0x29df44 name-medium, 55 B */
extern char stock_memset_sync[]; /* 0x29dfac name-low, 111 B */
extern char stock_memcpy_sync[]; /* 0x29e01b name-low, 241 B */
extern char stock_bdma_type_to_device_pair[]; /* 0x29e174 name-medium, 158 B */
extern char stock_bdma_copy_by_type[]; /* 0x29e9d7 name-medium, 187 B */
extern char stock_flash_read_checked[]; /* 0x29eb2a name-medium, 122 B */
extern char stock_font_buffers_reset[]; /* 0x29ec0b name-medium, 34 B */
extern char stock_resource_heap_reset[]; /* 0x29f0de name-medium, 17 B */
extern char stock_gfx_image_alloc_register[]; /* 0x29f900 name-medium, 71 B */
extern char stock_boot_logo_partition_register[]; /* 0x29fa47 name-medium, 256 B */
extern char stock_boot_logo_partition_load[]; /* 0x29fb47 name-medium, 272 B */
extern char stock_osd_string_length[]; /* 0x2a0820 name-low, 94 B */
extern char stock_osd_text_line_draw[]; /* 0x2a087e name-medium, 1317 B */
extern char stock_osd_text_draw_with_glyph_info[]; /* 0x2a0da3 name-low, 770 B */
extern char stock_osd_gfx_blit_gwin_to_gwin[]; /* 0x2a24d0 name-low, 293 B */
extern char stock_gfx_image_slot_register[]; /* 0x2a26fb name-medium, 163 B */
extern char stock_set_g472530_b[]; /* 0x2a27c0 name-low, 10 B */
extern char stock_font_glyph_index[]; /* 0x2a27ef name-medium, 353 B */
extern char stock_ge_font_register[]; /* 0x2a2abb name-medium, 316 B */
extern char stock_bdma_check_devices[]; /* 0x2a2ca9 name-low, 94 B */
extern char stock_bdma_device_config[]; /* 0x2a2d1f name-medium, 58 B */
extern char stock_bdma_run_job[]; /* 0x2a2dcc name-low, 399 B */
extern char stock_bdma_transfer_simple[]; /* 0x2a33af name-low, 169 B */
extern char stock_bdma_device_width_code[]; /* 0x2a3726 name-low, 41 B */
extern char stock_bdma_set_source_config[]; /* 0x2a374f name-medium, 38 B */
extern char stock_stub_bdma_set_param[]; /* 0x2a37f3 name-low, 4 B */
extern char stock_bdma_set_width_nibble[]; /* 0x2a3868 name-medium, 36 B */
extern char stock_bdma_trigger[]; /* 0x2a3911 name-medium, 30 B */
extern char stock_bdma_clear_status[]; /* 0x2a39d4 name-medium, 27 B */
extern char stock_bdma_debug_dump_stub[]; /* 0x2a39ef name-medium, 39 B */
extern char stock_serflash_init[]; /* 0x2a3b34 name-medium, 249 B */
extern char stock_stub_flash_wait_true_b[]; /* 0x2a3c76 name-low, 4 B */
extern char stock_stub_flash_wait_true_a[]; /* 0x2a3c7a name-low, 4 B */
extern char stock_serflash_wait_write_done_stubbed[]; /* 0x2a3c7e name-medium, 61 B */
extern char stock_serflash_chip_info_load[]; /* 0x2a40cf name-medium, 92 B */
extern char stock_mmio_regions_init[]; /* 0x2a416f name-medium, 150 B */
extern char stock_mmio_module_region_kind[]; /* 0x2a429b name-medium, 242 B */
extern char stock_mmio_region_by_kind[]; /* 0x2a438d name-medium, 82 B */
extern char stock_char_device_close[]; /* 0x2a4449 name-medium, 50 B */
extern char stock_table_find_index_37f814[]; /* 0x2a45eb name-medium, 32 B */
extern char stock_boot_protect_window_write[]; /* 0x2a46ee name-low, 423 B */
extern char stock_ge_call_2caa[]; /* 0x2a4cee name-medium, 39 B */
extern char stock_ge_call_if_initialised_4510_family[]; /* 0x2a4d15 name-medium, 29 B */
extern char stock_ge_draw_bitmap[]; /* 0x2a4eb8 name-medium, 233 B */
extern char stock_ge_call_with_two_addresses[]; /* 0x2a50bb name-medium, 78 B */
extern char stock_ge_draw_rect[]; /* 0x2a51e0 name-medium, 426 B */
extern char stock_ge_draw_line[]; /* 0x2a54dd name-low, 421 B */
extern char stock_ge_set_const_color[]; /* 0x2a5728 name-medium, 87 B */
extern char stock_osd_ge_init[]; /* 0x2a5853 name-medium, 111 B */
extern char stock_ge_bitblit[]; /* 0x2a70a3 name-low, 1222 B */
extern char stock_ge_set_reg0_bit15_checked[]; /* 0x2a7a50 name-medium, 12 B */
extern char stock_ge_set_chip_table[]; /* 0x2a7dad name-medium, 13 B */
extern char stock_ge_wait_queue_space[]; /* 0x2a81a9 name-medium, 228 B */
extern char stock_ge_wait_idle[]; /* 0x2a82e8 name-low, 111 B */
extern char stock_ge_read_record_u16[]; /* 0x2a83a7 name-high, 192 B */
extern char stock_ge_reg2b_low_byte_set[]; /* 0x2a859b name-low, 158 B */
extern char stock_ge_set_reg0_bit10[]; /* 0x2a8639 name-low, 64 B */
extern char stock_ge_set_reg12_coefficient[]; /* 0x2a8679 name-low, 73 B */
extern char stock_ge_init_hardware[]; /* 0x2a877f name-medium, 301 B */
extern char stock_gop_translate_color_format[]; /* 0x2a8ab1 name-low, 192 B */
extern char stock_gop_fb_list_unlink[]; /* 0x2a8bef name-medium, 199 B */
extern char stock_gop_fb_format_to_hw_code[]; /* 0x2a8cb6 name-low, 177 B */
extern char stock_gop_gwin_has_valid_fb[]; /* 0x2a8d9d name-low, 157 B */
extern char stock_gop_adjust_gwin_geometry[]; /* 0x2a8e93 name-medium, 181 B */
extern char stock_gop_set_v_stretch_checked[]; /* 0x2a9008 name-medium, 86 B */
extern char stock_gop_set_h_stretch_checked[]; /* 0x2a905e name-low, 93 B */
extern char stock_gop_get_fbid_of_gwin[]; /* 0x2a91a8 name-low, 139 B */
extern char stock_gop_destroy_fb[]; /* 0x2a9233 name-low, 207 B */
extern char stock_gop_destroy_fb_api[]; /* 0x2a9302 name-medium, 55 B */
extern char stock_gop_fb_slot_taken[]; /* 0x2a934d name-low, 73 B */
extern char stock_gop_find_free_fbid[]; /* 0x2a9396 name-medium, 67 B */
extern char stock_gop_gwin_has_valid_fb_api[]; /* 0x2a93d9 name-low, 63 B */
extern char stock_gop_get_pair_10_11[]; /* 0x2a9512 name-medium, 129 B */
extern char stock_gop_context_create[]; /* 0x2a9593 name-medium, 320 B */
extern char stock_gop_plane_set_1f38_bit15[]; /* 0x2a96d3 name-medium, 79 B */
extern char stock_gop_get_current_plane[]; /* 0x2a9722 name-medium, 24 B */
extern char stock_gop_palette_init[]; /* 0x2a978a name-medium, 88 B */
extern char stock_gop_gwin_is_enabled_api[]; /* 0x2a97e2 name-low, 78 B */
extern char stock_gop_enabled_gwin_mask[]; /* 0x2a9830 name-low, 91 B */
extern char stock_gop_gwin_enable[]; /* 0x2a988b name-medium, 243 B */
extern char stock_gop_gwin_set_blending[]; /* 0x2a997e name-medium, 97 B */
extern char stock_gop_index_of_gwin[]; /* 0x2a9c03 name-medium, 384 B */
extern char stock_gop_adjust_fb_address[]; /* 0x2a9d83 name-low, 226 B */
extern char stock_gop_switch_plane[]; /* 0x2a9f6a name-medium, 69 B */
extern char stock_gop_window_update[]; /* 0x2a9faf name-medium, 1105 B */
extern char stock_gop_destroy_gwin[]; /* 0x2aa4c3 name-low, 241 B */
extern char stock_gop_gwin_set_win_info[]; /* 0x2aa5b4 name-low, 2015 B */
extern char stock_gop_map_fb_to_gwin[]; /* 0x2aad93 name-medium, 326 B */
extern char stock_gop_gwin_set_position[]; /* 0x2aaedd name-medium, 381 B */
extern char stock_gop_create_window[]; /* 0x2ab45e name-medium, 351 B */
extern char stock_gop_set_plane_hstart[]; /* 0x2ab5bd name-medium, 388 B */
extern char stock_gop_set_stretch_window[]; /* 0x2ab741 name-medium, 279 B */
extern char stock_gop_plane_init[]; /* 0x2ab858 name-medium, 114 B */
extern char stock_gop_driver_init[]; /* 0x2ab8ca name-medium, 1318 B */
extern char stock_gop_drv_plane_of_gwin[]; /* 0x2abe06 name-low, 85 B */
extern char stock_gop_ctx_flag_1cf0_set[]; /* 0x2abf2d name-low, 6 B */
extern char stock_gop_ctx_byte_1868_1[]; /* 0x2abf33 name-medium, 9 B */
extern char stock_gop_get_address_unit[]; /* 0x2abf3c name-medium, 24 B */
extern char stock_gop_set_bit_1f38[]; /* 0x2abfb0 name-medium, 92 B */
extern char stock_gop_set_reg_1f1c[]; /* 0x2ac00c name-medium, 66 B */
extern char stock_gop_gwin_is_enabled[]; /* 0x2ac0e1 name-low, 289 B */
extern char stock_gop_status_bit[]; /* 0x2ac3f3 name-medium, 126 B */
extern char stock_gop_set_gwin_address[]; /* 0x2ac5da name-medium, 74 B */
extern char stock_gop_write_window_geometry[]; /* 0x2ac638 name-medium, 1109 B */
extern char stock_gop_set_gwin_info[]; /* 0x2aca8d name-medium, 1711 B */
extern char stock_gop_read_window_geometry[]; /* 0x2ad13c name-medium, 945 B */
extern char stock_gop_checked_tail_call[]; /* 0x2ad4ed name-medium, 71 B */
extern char stock_gop_set_stretch_x[]; /* 0x2ad534 name-medium, 147 B */
extern char stock_gop_select_plane_bank[]; /* 0x2ad5c7 name-medium, 12 B */
extern char stock_gop_set_plane_bit13[]; /* 0x2ad5d3 name-medium, 144 B */
extern char stock_gop_set_plane_bit12[]; /* 0x2ad663 name-medium, 144 B */
extern char stock_gop_set_v_stretch[]; /* 0x2ad987 name-medium, 389 B */
extern char stock_gop_set_h_stretch[]; /* 0x2adb0c name-low, 727 B */
extern char stock_gop_set_reg_1f48[]; /* 0x2adf6f name-medium, 110 B */
extern char stock_gop_gwin_read_hw_info[]; /* 0x2ae100 name-low, 1655 B */
extern char stock_gop_mux_default_for_ctx[]; /* 0x2ae777 name-low, 8 B */
extern char stock_gop_gwin_write_field12[]; /* 0x2ae77f name-medium, 115 B */
extern char stock_gop_drv_gwin_set_blending[]; /* 0x2ae7f2 name-medium, 99 B */
extern char stock_gop1_palette_write_range[]; /* 0x2ae855 name-medium, 414 B */
extern char stock_gop_palette_set_queue_buffer[]; /* 0x2aedc7 name-medium, 214 B */
extern char stock_gop_init_plane[]; /* 0x2aeec7 name-medium, 675 B */
extern char stock_gop_context_init_static[]; /* 0x2af16a name-medium, 281 B */
extern char stock_gop_map_register_bases[]; /* 0x2af283 name-medium, 113 B */
extern char stock_gop_chip_config_init[]; /* 0x2af375 name-medium, 126 B */
extern char stock_gop_drv_plane_gwin_count[]; /* 0x2af3f3 name-low, 55 B */
extern char stock_gop_drv_gwin_id_of_plane_index[]; /* 0x2af42a name-low, 106 B */
extern char stock_gop_reg_read_u16[]; /* 0x2af4d9 name-medium, 194 B */
extern char stock_gop_reg_write_u16[]; /* 0x2af646 name-medium, 321 B */
extern char stock_gop_clear_reg0_bit9[]; /* 0x2af787 name-medium, 52 B */
extern char stock_gop_gwin_set_format_field[]; /* 0x2af7bb name-medium, 160 B */
extern char stock_riu_write16_indexed_masked[]; /* 0x2af85b name-medium, 59 B */
extern char stock_riu_write32_mapped[]; /* 0x2af896 name-medium, 112 B */
extern char stock_gop_gwin_set_alpha_blending[]; /* 0x2af935 name-medium, 343 B */
extern char stock_gop_set_destination[]; /* 0x2afa93 name-low, 156 B */
extern char stock_gop_set_mux_default[]; /* 0x2afb2f name-medium, 30 B */
extern char stock_gop_mux_set_enable_bit[]; /* 0x2afb9d name-medium, 340 B */
extern char stock_gop_mux_move_to_position2[]; /* 0x2afcf1 name-medium, 143 B */
extern char stock_gop_destination_mux_set[]; /* 0x2afd80 name-medium, 614 B */
extern char stock_gop_get_destination[]; /* 0x2affee name-low, 182 B */
extern char stock_gop_mux_update_2f0a[]; /* 0x2b00a4 name-medium, 230 B */
extern char stock_gop_read_1476_bit[]; /* 0x2b0298 name-medium, 94 B */
extern char stock_gop_private_init[]; /* 0x2b02f6 name-medium, 48 B */
extern char stock_gop_append_record[]; /* 0x2b0326 name-medium, 105 B */
extern char stock_tick_timer_start[]; /* 0x2b03d3 name-medium, 42 B */
extern char stock_cpu_clock_change[]; /* 0x2b0423 name-low, 40 B */
extern char stock_alloc_flushed[]; /* 0x2b04c3 name-low, 44 B */
extern char stock_cpu_clock_get_hz[]; /* 0x2b06bb name-medium, 168 B */
extern char stock_cpu_clock_set_hz[]; /* 0x2b0763 name-low, 226 B */
extern char stock_menuload_reset[]; /* 0x2b0845 name-medium, 50 B */
extern char stock_menuload_append_pair[]; /* 0x2b0877 name-medium, 75 B */
extern char stock_menuload_close_and_fire[]; /* 0x2b09a9 name-medium, 147 B */
extern char stock_menuload_is_empty_and_idle[]; /* 0x2b0c5a name-medium, 60 B */
extern char stock_menuload_push_with_bank[]; /* 0x2b0c9e name-low, 243 B */
extern char stock_queued_reg_write_masked[]; /* 0x2b0d91 name-medium, 201 B */
extern char stock_menuload_queue_word[]; /* 0x2b0e5a name-medium, 234 B */
extern char stock_menuload_write_register[]; /* 0x2b0f54 name-low, 354 B */
extern char stock_menuload_bank_select_mask[]; /* 0x2b1165 name-low, 7 B */
extern char stock_menuload_mutex_release[]; /* 0x2b1210 name-medium, 12 B */
extern char stock_menuload_mutex_obtain[]; /* 0x2b121c name-medium, 16 B */
extern char stock_menuload_set_flag[]; /* 0x2b122c name-medium, 34 B */
extern char stock_reg_write16_masked_locked[]; /* 0x2b134d name-medium, 76 B */
extern char stock_reg_read16_locked[]; /* 0x2b1399 name-medium, 60 B */
extern char stock_menuload_bank_supported[]; /* 0x2b1546 name-low, 72 B */
extern char stock_xc_bank_base_by_flag[]; /* 0x2b15d2 name-medium, 38 B */
extern char stock_menuload_reset_engines[]; /* 0x2b15f8 name-medium, 109 B */
extern char stock_menuload_clear_bank_bytes[]; /* 0x2b1665 name-medium, 71 B */
extern char stock_menuload_select_banks[]; /* 0x2b16ac name-medium, 39 B */
extern char stock_menuload_set_bit1_2f28[]; /* 0x2b16d3 name-medium, 33 B */
extern char stock_menuload_set_count[]; /* 0x2b16f4 name-medium, 17 B */
extern char stock_menuload_engine_config[]; /* 0x2b1705 name-medium, 77 B */
extern char stock_menuload_set_bit12_2f20[]; /* 0x2b1752 name-medium, 39 B */
extern char stock_menuload_set_bit13[]; /* 0x2b1779 name-medium, 39 B */
extern char stock_menuload_set_2f04_low[]; /* 0x2b17a0 name-medium, 22 B */
extern char stock_menuload_set_trigger[]; /* 0x2b17b6 name-medium, 39 B */
extern char stock_menuload_set_buffer_address[]; /* 0x2b17dd name-medium, 60 B */
extern char stock_menuload_set_length[]; /* 0x2b1819 name-medium, 13 B */
extern char stock_osd_font_upload_2bpp[]; /* 0x2b1843 name-medium, 510 B */
extern char stock_osd_font_upload_1bpp_rle[]; /* 0x2b1a41 name-medium, 445 B */
extern char stock_glyph_shift_columns[]; /* 0x2b1bfe name-low, 166 B */
extern char stock_osd_font_write_glyph_1bpp[]; /* 0x2b1dee name-low, 119 B */
extern char stock_osd_text_pack_cells[]; /* 0x2b1e65 name-low, 1466 B */
extern char stock_glyph_merge_shifted[]; /* 0x2b24d7 name-low, 106 B */
extern char stock_osd_string_pad_to_12[]; /* 0x2b2541 name-medium, 242 B */
extern char stock_osd_string_render_glyph_merge[]; /* 0x2b2633 name-medium, 2122 B */
extern char stock_colour_record_bit0_set[]; /* 0x2b2e7d name-low, 59 B */
extern char stock_any_colour_offset_nonzero[]; /* 0x2b2eb8 name-medium, 59 B */
extern char stock_window_csc_matrix_select[]; /* 0x2b2ef3 name-low, 353 B */
extern char stock_colour_record_effective_gains_compute[]; /* 0x2b30bd name-low, 96 B */
extern char stock_window_rgb_gain_apply_masters[]; /* 0x2b3132 name-low, 96 B */
extern char stock_reset_ace_controls_to_neutral[]; /* 0x2b3192 name-medium, 160 B */
extern char stock_load_gamut_matrix_3x3[]; /* 0x2b3232 name-medium, 257 B */
extern char stock_program_colour_matrix_3x3[]; /* 0x2b3333 name-medium, 255 B */
extern char stock_reset_window_gain_stage[]; /* 0x2b3432 name-medium, 242 B */
extern char stock_set_gamut_matrix_enable[]; /* 0x2b3524 name-medium, 153 B */
extern char stock_colour_set_matrix_38[]; /* 0x2b363f name-medium, 23 B */
extern char stock_window_set_linear_gain_stage_enable[]; /* 0x2b3656 name-low, 144 B */
extern char stock_write_window_gains_linear_stage[]; /* 0x2b36e6 name-medium, 242 B */
extern char stock_hdr_matrix_clamp_bit_set[]; /* 0x2b37d8 name-medium, 138 B */
extern char stock_window_rgb_offset_regs_write[]; /* 0x2b3862 name-medium, 232 B */
extern char stock_window_output_gain_stage_enable_set[]; /* 0x2b394a name-low, 141 B */
extern char stock_write_window_gains_output_stage[]; /* 0x2b39d7 name-medium, 236 B */
extern char stock_write_window_gains[]; /* 0x2b3ac3 name-medium, 30 B */
extern char stock_set_colour_matrix_control[]; /* 0x2b3ae1 name-low, 157 B */
extern char stock_compose_program_matrix_rgb[]; /* 0x2b3b7e name-medium, 467 B */
extern char stock_set_window_master_gain[]; /* 0x2b3d95 name-medium, 56 B */
extern char stock_compose_program_matrix_hue_sat[]; /* 0x2b3dcd name-medium, 330 B */
extern char stock_set_window_rgb_gains_yuv[]; /* 0x2b3f17 name-medium, 68 B */
extern char stock_colour_records_init[]; /* 0x2b3f5b name-medium, 252 B */
extern char stock_set_window_master_gain_yuv[]; /* 0x2b4057 name-medium, 56 B */
extern char stock_build_hue_sat_matrix[]; /* 0x2b411d name-low, 141 B */
extern char stock_ace_set_hue[]; /* 0x2b41aa name-low, 47 B */
extern char stock_ace_set_saturation[]; /* 0x2b41d9 name-low, 47 B */
extern char stock_ace_set_all[]; /* 0x2b4208 name-low, 89 B */
extern char stock_primaries_clear[]; /* 0x2b43d4 name-low, 29 B */
extern char stock_hdr_peak_black_param_build[]; /* 0x2b43f1 name-low, 352 B */
extern char stock_primaries_to_xyz2rgb_matrix[]; /* 0x2b45e1 name-low, 709 B */
extern char stock_mat3x3_invert_float[]; /* 0x2b48a6 name-low, 529 B */
extern char stock_hdr_metadata_changed[]; /* 0x2b4bb0 name-low, 108 B */
extern char stock_hdr_override_block_copy[]; /* 0x2b4c1c name-medium, 45 B */
extern char stock_hdr_metadata_sanitise[]; /* 0x2b4cad name-low, 111 B */
extern char stock_window_source_type[]; /* 0x2b4d2a name-medium, 61 B */
extern char stock_hdr_active_get[]; /* 0x2b4d67 name-medium, 10 B */
extern char stock_smart_hdr_picture_controls_set[]; /* 0x2b4d71 name-low, 197 B */
extern char stock_hdr_set_display_params[]; /* 0x2b4e36 name-medium, 351 B */
extern char stock_hdr_override_clear[]; /* 0x2b4f95 name-medium, 83 B */
extern char stock_hdr_constants_load_with_overrides[]; /* 0x2b4fe8 name-medium, 371 B */
extern char stock_hdr_infoframe_read_and_parse[]; /* 0x2b5175 name-medium, 649 B */
extern char stock_hdr_get_window_metadata[]; /* 0x2b53fe name-medium, 45 B */
extern char stock_hdr_metadata_get_sanitised[]; /* 0x2b542b name-low, 86 B */
extern char stock_hdr_gamut_matrix_build_apply[]; /* 0x2b54ed name-medium, 661 B */
extern char stock_hdr_source_primaries_select[]; /* 0x2b5782 name-low, 977 B */
extern char stock_hdr_mode_apply[]; /* 0x2b5bc7 name-low, 1694 B */
extern char stock_hdr_mode_event_handler[]; /* 0x2b6265 name-low, 889 B */
extern char stock_pow_u16_q12[]; /* 0x2b65de name-medium, 223 B */
extern char stock_pow_code_q12[]; /* 0x2b66bd name-medium, 56 B */
extern char stock_pow_u16_q12_wide_b[]; /* 0x2b6798 name-low, 251 B */
extern char stock_pow_q16_0to2[]; /* 0x2b6917 name-medium, 42 B */
extern char stock_tone_curve_pq_to_gamma22[]; /* 0x2b6cf5 name-medium, 367 B */
extern char stock_tone_curve_generate_knee_power[]; /* 0x2b6e64 name-low, 1238 B */
extern char stock_pq_st2084_lut513_build[]; /* 0x2b733a name-medium, 470 B */
extern char stock_window0_capture_height[]; /* 0x2b765c name-medium, 59 B */
extern char stock_window_set_gamma_autodownload[]; /* 0x2b7721 name-low, 105 B */
extern char stock_set_hdr_block_frame_size[]; /* 0x2b778a name-low, 152 B */
extern char stock_window_scaler_bk7b_reg6e_write[]; /* 0x2b7832 name-low, 75 B */
extern char stock_gamut_matrix_3x3_write_bk7b[]; /* 0x2b787d name-low, 112 B */
extern char stock_gamut_matrix_load_identity[]; /* 0x2b78ed name-medium, 163 B */
extern char stock_hdr_gamut_matrix_quantise_apply[]; /* 0x2b7990 name-medium, 374 B */
extern char stock_lut_segment_config_7c80[]; /* 0x2b7b06 name-low, 865 B */
extern char stock_program_xc_7a_80_96[]; /* 0x2b7e78 name-medium, 202 B */
extern char stock_lut_node_table_7c80_init[]; /* 0x2b7f56 name-low, 1685 B */
extern char stock_hdr_ycc_to_rgb_coefficients_load[]; /* 0x2b85eb name-low, 345 B */
extern char stock_hdr_bank_registers_configure[]; /* 0x2b8744 name-low, 341 B */
extern char stock_lut_upload_nodes[]; /* 0x2b8899 name-medium, 942 B */
extern char stock_tone_lut2_load_enable[]; /* 0x2b8c47 name-medium, 178 B */
extern char stock_xc_lut_bank_7a90_identity_load[]; /* 0x2b8dcd name-medium, 308 B */
extern char stock_reset_xc_7a_lut_stage[]; /* 0x2b8f01 name-medium, 258 B */
extern char stock_csc_rgb2ycc_matrix_load[]; /* 0x2b9003 name-low, 777 B */
extern char stock_ycc_to_rgb_matrix_load_by_colorimetry[]; /* 0x2b930c name-medium, 725 B */
extern char stock_hdr_matrix3x3_registers_load[]; /* 0x2b95e1 name-medium, 498 B */
extern char stock_hdr_csc_stage_load_dispatch[]; /* 0x2b9841 name-low, 35 B */
extern char stock_window_setup_autodownload_67[]; /* 0x2b9864 name-medium, 180 B */
extern char stock_hdr_ycc_coef_wrapper[]; /* 0x2b9918 name-medium, 113 B */
extern char stock_hdr_metadata_store_chromaticity[]; /* 0x2b9989 name-medium, 72 B */
extern char stock_cfd_send_cmd_0f[]; /* 0x2b99d1 name-medium, 94 B */
extern char stock_cfd_send_cmd_0c[]; /* 0x2b9a2f name-medium, 83 B */
extern char stock_cfd_send_cmd_11[]; /* 0x2b9a82 name-medium, 83 B */
extern char stock_cfd_send_panel_info[]; /* 0x2b9ad5 name-medium, 381 B */
extern char stock_cfd_send_cmd_14[]; /* 0x2b9c52 name-medium, 121 B */
extern char stock_cfd_set_input_format[]; /* 0x2b9d10 name-medium, 364 B */
extern char stock_cfd_wait_wrapper[]; /* 0x2ba0a7 name-medium, 18 B */
extern char stock_program_xc_4e_window[]; /* 0x2ba0d7 name-low, 240 B */
extern char stock_get_window_source_format[]; /* 0x2ba226 name-medium, 114 B */
extern char stock_reg_handle_make[]; /* 0x2ba298 name-medium, 63 B */
extern char stock_reg_handle_high_byte[]; /* 0x2ba2d7 name-medium, 51 B */
extern char stock_reg_handle_make_window[]; /* 0x2ba30a name-medium, 51 B */
extern char stock_win_lane_bit0[]; /* 0x2ba33d name-low, 5 B */
extern char stock_csc_matrix_save[]; /* 0x2ba342 name-medium, 44 B */
extern char stock_mat3_mul_q10[]; /* 0x2ba36e name-low, 84 B */
extern char stock_picture_matrix_compose[]; /* 0x2ba3c2 name-low, 327 B */
extern char stock_color_format_decode[]; /* 0x2ba509 name-low, 367 B */
extern char stock_matrix3x3_invert_q50000[]; /* 0x2ba678 name-low, 911 B */
extern char stock_cfd_csc_matrix_build[]; /* 0x2baa07 name-low, 1182 B */
extern char stock_tc_descriptor_fill[]; /* 0x2baea5 name-low, 572 B */
extern char stock_pow_u16_q12_wide[]; /* 0x2bb165 name-medium, 251 B */
extern char stock_fixed_pow[]; /* 0x2bb260 name-medium, 711 B */
extern char stock_pow_q29_0to2[]; /* 0x2bb527 name-medium, 66 B */
extern char stock_pq_eotf_u16[]; /* 0x2bb569 name-low, 163 B */
extern char stock_eotf_power_linear_q16[]; /* 0x2bb60c name-medium, 132 B */
extern char stock_bt1886_inverse_eotf[]; /* 0x2bb690 name-low, 160 B */
extern char stock_colour_primaries_from_h273[]; /* 0x2bb730 name-low, 402 B */
extern char stock_gamut_desc_fill[]; /* 0x2bb8c2 name-medium, 171 B */
extern char stock_det3x3_s64[]; /* 0x2bb96d name-low, 305 B */
extern char stock_primaries_to_xyz_matrix[]; /* 0x2bba9e name-medium, 633 B */
extern char stock_gamut_matrix_compose[]; /* 0x2bbd17 name-low, 831 B */
extern char stock_gamut_matrix_green_remix[]; /* 0x2bc056 name-low, 551 B */
extern char stock_gamut_matrix_from_primaries[]; /* 0x2bc27d name-medium, 213 B */
extern char stock_eotf_power_linear_scaled[]; /* 0x2bc352 name-low, 205 B */
extern char stock_cfd_transfer_curve_generate[]; /* 0x2bc41f name-low, 1303 B */
extern char stock_oetf_power_linear[]; /* 0x2bc936 name-medium, 141 B */
extern char stock_cfd_transfer_curve_build[]; /* 0x2bc9c3 name-low, 724 B */
extern char stock_pq_inverse_eotf_q26[]; /* 0x2bcc97 name-low, 148 B */
extern char stock_sdr_to_pq_slope_table[]; /* 0x2bcd2b name-medium, 263 B */
extern char stock_cfd_write_135c02_0f[]; /* 0x2bce32 name-low, 12 B */
extern char stock_pq_ratio_line_fit_prepare[]; /* 0x2bce3e name-medium, 635 B */
extern char stock_reg_write_xc7b_3f[]; /* 0x2bd0b9 name-medium, 171 B */
extern char stock_sc_bk25_sub_color_matrix_write[]; /* 0x2bd19b name-low, 706 B */
extern char stock_write_color_matrix_bk25[]; /* 0x2bd45d name-low, 1379 B */
extern char stock_sc_bk0f_color_matrix_write[]; /* 0x2bd9c0 name-low, 724 B */
extern char stock_sc_bk10_output_matrix_write[]; /* 0x2bdc94 name-low, 841 B */
extern char stock_bk7a_window_block_d_set[]; /* 0x2bdfdd name-low, 380 B */
extern char stock_cfd_xc7a_reg02_bit5_enable[]; /* 0x2be197 name-low, 185 B */
extern char stock_xc7a_reg58_bit4_set[]; /* 0x2be26d name-low, 216 B */
extern char stock_bk7a_window_block_b_set[]; /* 0x2be37c name-low, 658 B */
extern char stock_bk7a_window_block_c_set[]; /* 0x2be689 name-low, 462 B */
extern char stock_bk7a_curve32_load[]; /* 0x2be8ce name-low, 970 B */
extern char stock_curve32_preset_apply[]; /* 0x2bec98 name-low, 435 B */
extern char stock_cfd_xc7a_reg01_bit0_enable[]; /* 0x2bee4b name-low, 181 B */
extern char stock_xc_bk5c_reg01_bit4_set[]; /* 0x2bef1d name-low, 136 B */
extern char stock_write_color_matrix_bk7b[]; /* 0x2befc0 name-low, 1582 B */
extern char stock_gamut_matrix_apply[]; /* 0x2bf5ee name-medium, 183 B */
extern char stock_cfd_lut_regs_program_f[]; /* 0x2bf6a5 name-low, 2839 B */
extern char stock_cfd_lut_regs_program_e[]; /* 0x2c01bc name-low, 3414 B */
extern char stock_cfd_lut_regs_program_block_b[]; /* 0x2c0f12 name-low, 6050 B */
extern char stock_cfd_lut_regs_program_block_a[]; /* 0x2c26b4 name-low, 8714 B */
extern char stock_lut1d_512x12_download_bk7a[]; /* 0x2c48be name-low, 1121 B */
extern char stock_xc_3dlut_download[]; /* 0x2c4d1f name-low, 4701 B */
extern char stock_xc_stage7a_setup_and_3dlut[]; /* 0x2c5f7c name-medium, 1357 B */
extern char stock_bk7a_window_block_a_set[]; /* 0x2c6a53 name-low, 680 B */
extern char stock_sc_bk18_bk1a_bk1b_limits_open[]; /* 0x2c6d3e name-low, 1110 B */
extern char stock_sc_bk1b_clip_limits_set[]; /* 0x2c7194 name-low, 1259 B */
extern char stock_cfd_gamma_lut_enable_set[]; /* 0x2c78da name-low, 260 B */
extern char stock_cfd_bk25_bit1_enable_set[]; /* 0x2c79de name-low, 277 B */
extern char stock_sc_bk25_linear_rgb_clip_presets[]; /* 0x2c7af3 name-medium, 1502 B */
extern char stock_sc_bk25_linear_rgb_comp_presets[]; /* 0x2c81f2 name-low, 1475 B */
extern char stock_cfd_degamma_lut_enable_set[]; /* 0x2c88d6 name-low, 260 B */
extern char stock_sc_bk0f_window_block_limits_set[]; /* 0x2c89da name-low, 1958 B */
extern char stock_sc_bk25_lut_download_257[]; /* 0x2c9180 name-low, 369 B */
extern char stock_cfd_lut_download_dispatch[]; /* 0x2c92f1 name-medium, 62 B */
extern char stock_cfd_load_transfer_curve[]; /* 0x2c932f name-medium, 291 B */
extern char stock_cfd_lut_regs_program_window_d[]; /* 0x2c9452 name-low, 3130 B */
extern char stock_cfd_lut_regs_program_c[]; /* 0x2ca08c name-low, 1609 B */
extern char stock_window_degamma_load_table_u32[]; /* 0x2cae2e name-low, 284 B */
extern char stock_hdr_block_bk79_bk7a_setup[]; /* 0x2caf4a name-low, 1562 B */
extern char stock_load_degamma_sram_bk2d[]; /* 0x2cb581 name-low, 1609 B */
extern char stock_cfd_transfer_curve_build_from_table[]; /* 0x2cbc2b name-medium, 322 B */
extern char stock_color_format_debug_names[]; /* 0x2cbd6d name-low, 306 B */
extern char stock_cfd_csc_apply[]; /* 0x2cbe9f name-low, 250 B */
extern char stock_csc_matrix_stage_dispatch[]; /* 0x2cc35b name-medium, 117 B */
extern char stock_picture_adjust_matrix_build[]; /* 0x2cc3d0 name-medium, 421 B */
extern char stock_picture_adjust_apply[]; /* 0x2cc575 name-medium, 81 B */
extern char stock_curve_segment_interpolate[]; /* 0x2cc609 name-low, 83 B */
extern char stock_tone_curve_knee_points[]; /* 0x2cc65c name-low, 236 B */
extern char stock_histogram_split_means[]; /* 0x2cc804 name-low, 244 B */
extern char stock_histogram_smooth_121[]; /* 0x2cc8f8 name-low, 69 B */
extern char stock_curve_upsample_32_to_256[]; /* 0x2cc93d name-low, 192 B */
extern char stock_histogram_cdf_inverse_lookup[]; /* 0x2cc9fd name-low, 80 B */
extern char stock_contrast_slope_weights[]; /* 0x2cca81 name-medium, 233 B */
extern char stock_curve_expand_256_to_512_12bit[]; /* 0x2ccb88 name-medium, 138 B */
extern char stock_cumulative_sum_256[]; /* 0x2ccc8a name-low, 35 B */
extern char stock_curve_stretch_ends[]; /* 0x2cccd1 name-medium, 126 B */
extern char stock_dlc_histogram_temporal_filter[]; /* 0x2ccd4f name-medium, 398 B */
extern char stock_dlc_curve_temporal_filter[]; /* 0x2ccedd name-medium, 391 B */
extern char stock_nits_to_pq10[]; /* 0x2cd064 name-medium, 218 B */
extern char stock_hdr_histogram_prepare_and_luma_stats[]; /* 0x2cd13e name-medium, 645 B */
extern char stock_tonemap_lut_set_low_bits[]; /* 0x2cd3c3 name-medium, 546 B */
extern char stock_tonemap_lut18_write_10bit[]; /* 0x2cd5e5 name-low, 263 B */
extern char stock_tonemap_lut18_write_table[]; /* 0x2cd6ec name-medium, 325 B */
extern char stock_oetf_gamma22_14bit[]; /* 0x2cd831 name-medium, 67 B */
extern char stock_dlc_tone_curve_build[]; /* 0x2cd874 name-medium, 565 B */
extern char stock_tonemap_curve_remap_to_peak[]; /* 0x2cdaa9 name-low, 285 B */
extern char stock_tonemap_mode1_dlc_curve[]; /* 0x2cdbc6 name-medium, 472 B */
extern char stock_tonemap_control_points_build[]; /* 0x2cdd9e name-low, 568 B */
extern char stock_reg16_read_masked[]; /* 0x2cdfd6 name-medium, 27 B */
extern char stock_reg16_read[]; /* 0x2cdff1 name-medium, 16 B */
extern char stock_tonemap_mode2_curve_build[]; /* 0x2ce001 name-low, 434 B */
extern char stock_tonemap_mode3_clipped_ramp_build[]; /* 0x2ce1b3 name-low, 214 B */
extern char stock_tonemap_reg_override_set[]; /* 0x2ce28d name-low, 221 B */
extern char stock_tonemap_param_sync[]; /* 0x2ce36e name-medium, 824 B */
extern char stock_tonemap_points_register_update[]; /* 0x2ce6a6 name-medium, 508 B */
extern char stock_tonemap_mode0_spline[]; /* 0x2ce8a2 name-medium, 1604 B */
extern char stock_cfd_colour_format_code[]; /* 0x2cf02f name-low, 123 B */
extern char stock_cfd_data_format_clamp[]; /* 0x2cf0aa name-low, 20 B */
extern char stock_cfd_reg_handle[]; /* 0x2cf0c2 name-medium, 63 B */
extern char stock_reg_read_discard_return_arg[]; /* 0x2cf117 name-medium, 26 B */
extern char stock_sc_blank_bit_test_always_true[]; /* 0x2cf131 name-medium, 81 B */
extern char stock_cfd_set_path_select[]; /* 0x2cf196 name-low, 107 B */
extern char stock_reg16_write_bit[]; /* 0x2cf201 name-low, 70 B */
extern char stock_cfd_window_size_write[]; /* 0x2cf247 name-low, 198 B */
extern char stock_cfd_set_79_0e_bits67[]; /* 0x2cf34d name-low, 102 B */
extern char stock_autodownload_trigger[]; /* 0x2cf926 name-low, 413 B */
extern char stock_autodownload_configure[]; /* 0x2cfac3 name-low, 537 B */
extern char stock_cfd_hw_init[]; /* 0x2cfcdc name-low, 380 B */
extern char stock_cfd_set_tone_map_params[]; /* 0x2d007c name-medium, 80 B */
extern char stock_cfd_set_sdr_ip_params[]; /* 0x2d00cc name-medium, 241 B */
extern char stock_cfd_set_hdr_ip_params[]; /* 0x2d01bd name-medium, 84 B */
extern char stock_cfd_set_main_control[]; /* 0x2d0211 name-medium, 574 B */
extern char stock_cfd_set_output_picture_params[]; /* 0x2d05a5 name-medium, 203 B */
extern char stock_cfd_set_output_format_params[]; /* 0x2d0745 name-low, 141 B */
extern char stock_cfd_ioctl_xc_cfd_control[]; /* 0x2d07d2 name-low, 5278 B */
extern char stock_clamp_low6_field_to_max[]; /* 0x2d1c70 name-medium, 29 B */
extern char stock_picture_record_clamp_bytes6_7[]; /* 0x2d1d90 name-low, 40 B */
extern char stock_cfd_clamp_block_modes[]; /* 0x2d1db8 name-low, 67 B */
extern char stock_picture_record_validate_a[]; /* 0x2d1dfb name-low, 816 B */
extern char stock_picture_record_validate_b[]; /* 0x2d212b name-medium, 779 B */
extern char stock_cfd_pipeline_resolve_byte4b[]; /* 0x2d2436 name-low, 89 B */
extern char stock_cfd_pipeline_resolve_byte4a[]; /* 0x2d248f name-low, 93 B */
extern char stock_cfd_pipeline_resolve_byte0b[]; /* 0x2d24ec name-low, 101 B */
extern char stock_picture_record_resolve_byte07_format_out[]; /* 0x2d2551 name-low, 147 B */
extern char stock_cfd_resolve_field_13_pipeline_case[]; /* 0x2d25e4 name-low, 339 B */
extern char stock_picture_record_resolve_byte06_out[]; /* 0x2d2737 name-low, 149 B */
extern char stock_cfd_resolve_field_3a[]; /* 0x2d27cc name-medium, 41 B */
extern char stock_cfd_block_resolve_byte46[]; /* 0x2d27fd name-low, 88 B */
extern char stock_cfd_resolve_field_36[]; /* 0x2d2855 name-low, 78 B */
extern char stock_cfd_resolve_field_12[]; /* 0x2d28a3 name-low, 78 B */
extern char stock_cfd_resolve_field_11[]; /* 0x2d28f1 name-low, 78 B */
extern char stock_cfd_resolve_field_0e[]; /* 0x2d298d name-low, 78 B */
extern char stock_cfd_resolve_field_0f[]; /* 0x2d29db name-low, 78 B */
extern char stock_cfd_resolve_field_0d[]; /* 0x2d2a29 name-low, 78 B */
extern char stock_cfd_resolve_field_0c[]; /* 0x2d2a77 name-low, 78 B */
extern char stock_cfd_pipeline_resolve_byte07[]; /* 0x2d2ac5 name-low, 96 B */
extern char stock_cfd_pipeline_resolve_byte3c[]; /* 0x2d2bc1 name-low, 102 B */
extern char stock_cfd_pipeline_resolve_byte39[]; /* 0x2d2c27 name-low, 102 B */
extern char stock_cfd_pipeline_resolve_byte30[]; /* 0x2d2d41 name-low, 116 B */
extern char stock_cfd_pipeline_resolve_byte2f[]; /* 0x2d2db5 name-low, 102 B */
extern char stock_cfd_pipeline_resolve_byte1b[]; /* 0x2d2e1b name-low, 102 B */
extern char stock_cfd_pipeline_resolve_byte1a[]; /* 0x2d2e81 name-low, 102 B */
extern char stock_cfd_pipeline_resolve_byte19[]; /* 0x2d2ee7 name-low, 102 B */
extern char stock_cfd_pipeline_resolve_byte18[]; /* 0x2d2f4d name-low, 108 B */
extern char stock_cfd_window_pipeline_apply[]; /* 0x2d3007 name-low, 834 B */
extern char stock_picture_record_resolve_auto[]; /* 0x2d3349 name-medium, 714 B */
extern char stock_picture_record_resolve_bytes6_7_and_latch[]; /* 0x2d3613 name-medium, 277 B */
extern char stock_cfd_block_resolve_byte4a[]; /* 0x2d3728 name-low, 109 B */
extern char stock_cfd_block_resolve_byte49[]; /* 0x2d3795 name-low, 109 B */
extern char stock_cfd_block_resolve_byte48[]; /* 0x2d3802 name-low, 109 B */
extern char stock_cfd_block_resolve_byte47[]; /* 0x2d386f name-low, 114 B */
extern char stock_picture_record_resolve_byte45[]; /* 0x2d38e1 name-low, 174 B */
extern char stock_cfd_block_resolve_byte44[]; /* 0x2d398f name-low, 109 B */
extern char stock_cfd_block_resolve_byte43[]; /* 0x2d39fc name-low, 105 B */
extern char stock_cfd_block_resolve_byte42[]; /* 0x2d3a65 name-low, 111 B */
extern char stock_cfd_block_resolve_byte41[]; /* 0x2d3ad4 name-low, 124 B */
extern char stock_picture_record_resolve_byte40[]; /* 0x2d3b50 name-low, 138 B */
extern char stock_cfd_block_resolve_byte3f[]; /* 0x2d3bda name-low, 124 B */
extern char stock_picture_record_resolve_byte3e[]; /* 0x2d3c56 name-low, 138 B */
extern char stock_cfd_block_resolve_byte39[]; /* 0x2d3ce0 name-low, 109 B */
extern char stock_picture_record_resolve_byte27[]; /* 0x2d3e31 name-low, 159 B */
extern char stock_cfd_block_resolve_byte21[]; /* 0x2d3ed0 name-low, 134 B */
extern char stock_picture_record_resolve_byte0d_pic[]; /* 0x2d3f56 name-low, 159 B */
extern char stock_cfd_resolve_field_09_pipeline_case[]; /* 0x2d3ff5 name-low, 238 B */
extern char stock_picture_record_resolve_byte8[]; /* 0x2d40e3 name-low, 173 B */
extern char stock_cfd_picture_record_apply[]; /* 0x2d41f9 name-low, 1427 B */
extern char stock_picture_record_resolve_byte06_pic[]; /* 0x2d478c name-low, 173 B */
extern char stock_cfd_block_record_build[]; /* 0x2d4839 name-medium, 654 B */
extern char stock_cfd_block_resolve_bytec[]; /* 0x2d4ac7 name-low, 126 B */
extern char stock_output_record_resolve_byte0d[]; /* 0x2d4b45 name-low, 140 B */
extern char stock_cfd_block_resolve_byteb[]; /* 0x2d4bd1 name-low, 129 B */
extern char stock_cfd_block_resolve_bytea[]; /* 0x2d4c52 name-low, 138 B */
extern char stock_cfd_apply_block_record[]; /* 0x2d4cdc name-medium, 452 B */
extern char stock_cfd_transfer_override_for_hdr[]; /* 0x2d4eb0 name-low, 22 B */
extern char stock_cfd_pick_best_format[]; /* 0x2d4ec6 name-low, 208 B */
extern char stock_cfd_rgb_format_to_yuv[]; /* 0x2d4f96 name-low, 51 B */
extern char stock_cfd_check_output_change[]; /* 0x2d4fc9 name-medium, 101 B */
extern char stock_cfd_reconcile_output_settings[]; /* 0x2d502e name-medium, 222 B */
extern char stock_cfd_set_window_hdr_case[]; /* 0x2d510c name-medium, 96 B */
extern char stock_cfd_format_defaults_in_b[]; /* 0x2d5211 name-low, 165 B */
extern char stock_cfd_format_defaults_out[]; /* 0x2d52b6 name-low, 163 B */
extern char stock_cfd_set_stage_output_format[]; /* 0x2d5471 name-low, 248 B */
extern char stock_cfd_fill_matrix_from_primaries[]; /* 0x2d5569 name-low, 182 B */
extern char stock_cfd_default_colorimetry[]; /* 0x2d562b name-low, 70 B */
extern char stock_cfd_default_luminance_record[]; /* 0x2d5671 name-medium, 63 B */
extern char stock_cfd_codes_from_colorimetry_field[]; /* 0x2d56b0 name-low, 135 B */
extern char stock_cfd_format_from_colorimetry[]; /* 0x2d5737 name-low, 223 B */
extern char stock_cfd_resolve_colorimetry[]; /* 0x2d5816 name-low, 292 B */
extern char stock_cfd_transfer_from_format[]; /* 0x2d593a name-low, 85 B */
extern char stock_cfd_format_defaults_block[]; /* 0x2d598f name-low, 163 B */
extern char stock_picture_adjust_apply_with_defaults[]; /* 0x2d5a3a name-medium, 51 B */
extern char stock_cfd_debug_copy_params[]; /* 0x2d5a6d name-low, 238 B */
extern char stock_cfd_resolve_and_validate_all[]; /* 0x2d5b5b name-medium, 3303 B */
extern char stock_clamp_u16_in_place[]; /* 0x2d6842 name-low, 31 B */
extern char stock_cfd_clamp_picture_flags_31_32[]; /* 0x2d6865 name-low, 24 B */
extern char stock_cfd_control_records_init_auto[]; /* 0x2d68bf name-low, 1041 B */
extern char stock_cfd_context_defaults_init[]; /* 0x2d6cd8 name-none, 489 B */
extern char stock_cfd_picture_record_init_auto_tail[]; /* 0x2d6ec1 name-low, 995 B */
extern char stock_struct_field_copy_blob[]; /* 0x2d72a4 name-none, 1443 B */
extern char stock_cfd_format_record_preset_e[]; /* 0x2d8562 name-none, 681 B */
extern char stock_cfd_format_record_preset_b[]; /* 0x2d8bc9 name-none, 731 B */
extern char stock_cfd_format_record_preset_c[]; /* 0x2d8ea4 name-none, 704 B */
extern char stock_cfd_format_record_preset_d[]; /* 0x2d9164 name-none, 679 B */
extern char stock_cfd_fixup_output_modes[]; /* 0x2d940b name-medium, 151 B */
extern char stock_cfd_validate_input_record[]; /* 0x2d94a2 name-low, 652 B */
extern char stock_cfd_validate_primaries_xy[]; /* 0x2d972e name-low, 110 B */
extern char stock_cfd_validate_panel_record[]; /* 0x2d979c name-low, 60 B */
extern char stock_cfd_validate_hdr_output_record[]; /* 0x2d97d8 name-low, 240 B */
extern char stock_cfd_validate_mastering_display_record[]; /* 0x2d98c8 name-low, 164 B */
extern char stock_cfd_validate_luminance_record[]; /* 0x2d996c name-low, 116 B */
extern char stock_cfd_validate_flag[]; /* 0x2d99e5 name-medium, 19 B */
extern char stock_cfd_store_main_control[]; /* 0x2d99f8 name-low, 58 B */
extern char stock_cfd_store_hdr_ip_params[]; /* 0x2d9a32 name-medium, 77 B */
extern char stock_cfd_store_tone_map_params[]; /* 0x2d9b0d name-medium, 29 B */
extern char stock_cfd_store_output_format_params[]; /* 0x2d9b2a name-medium, 53 B */
extern char stock_cfd_store_picture_params[]; /* 0x2d9b5f name-medium, 89 B */
extern char stock_cfd_set_output_flag_byte[]; /* 0x2d9bf6 name-medium, 45 B */
extern char stock_cfd_test_override_load[]; /* 0x2d9ce9 name-medium, 527 B */
extern char stock_cfd_main_update[]; /* 0x2d9ef8 name-medium, 760 B */
extern char stock_read_101ef2_with_c83e[]; /* 0x2da1f0 name-medium, 79 B */
extern char stock_clear_flags_4752ea[]; /* 0x2da4b0 name-medium, 20 B */
extern char stock_dlc_set_limited_range_flag[]; /* 0x2da4c4 name-medium, 37 B */
extern char stock_dynamic_dimmer_limits_set[]; /* 0x2da4f3 name-low, 92 B */
extern char stock_sample_window_average_threshold[]; /* 0x2da54f name-low, 484 B */
extern char stock_dlc_init_pixel_threshold[]; /* 0x2da8b0 name-low, 513 B */
extern char stock_frame_is_black[]; /* 0x2daab1 name-medium, 214 B */
extern char stock_dynamic_dimming_step[]; /* 0x2dab87 name-medium, 821 B */
extern char stock_dlc_stretch_curve_step[]; /* 0x2daebc name-medium, 1132 B */
extern char stock_dynamic_dimming_manager[]; /* 0x2db328 name-medium, 392 B */
extern char stock_dlc_luma_curve_generate[]; /* 0x2db4b0 name-low, 1556 B */
extern char stock_ld_ctx_set_byte_01[]; /* 0x2dbac4 name-medium, 13 B */
extern char stock_ld_ctx_region_len_set[]; /* 0x2dbad1 name-low, 13 B */
extern char stock_ld_ctx_region_len_get[]; /* 0x2dbade name-low, 13 B */
extern char stock_ld_ctx_dram_start_set[]; /* 0x2dbaeb name-low, 13 B */
extern char stock_ld_ctx_dram_start_get[]; /* 0x2dbaf8 name-low, 13 B */
extern char stock_ld_ctx_set_word_0x18[]; /* 0x2dbb05 name-medium, 13 B */
extern char stock_ld_ctx_get_word_0x18[]; /* 0x2dbb12 name-medium, 13 B */
extern char stock_ld_dram_base[]; /* 0x2dbb1f name-low, 126 B */
extern char stock_ld_run_init_callback[]; /* 0x2dbbbf name-medium, 29 B */
extern char stock_set_g4791f6_b[]; /* 0x2dbbdc name-low, 10 B */
extern char stock_ld_led_buffer_ptr[]; /* 0x2dbbe6 name-low, 27 B */
extern char stock_ld_zone_histogram[]; /* 0x2dbc82 name-low, 114 B */
extern char stock_ld_read_statistics_element[]; /* 0x2dbcf4 name-low, 135 B */
extern char stock_ld_write_ldb[]; /* 0x2dbd7b name-low, 1687 B */
extern char stock_ld_curve_peek_poke[]; /* 0x2dd4f7 name-low, 117 B */
extern char stock_ld_config_to_registers[]; /* 0x2ddb00 name-low, 366 B */
extern char stock_ld_setup_grid_buffers[]; /* 0x2ddc6e name-medium, 2004 B */
extern char stock_ld_setup_statistics[]; /* 0x2de442 name-low, 260 B */
extern char stock_ld_load_edge2d_table[]; /* 0x2de546 name-medium, 427 B */
extern char stock_ld_load_compensation_lut_4e[]; /* 0x2de6f1 name-low, 78 B */
extern char stock_ld_load_compensation_lut[]; /* 0x2de73f name-low, 78 B */
extern char stock_ld_setup[]; /* 0x2de78d name-medium, 337 B */
extern char stock_ld_frame_routine[]; /* 0x2de8de name-low, 593 B */
extern char stock_irq_dispatch[]; /* 0x2deda7 name-medium, 254 B */
extern char stock_irq_mask_all[]; /* 0x2deedb name-medium, 162 B */
extern char stock_format_core_buffer_copy[]; /* 0x2df287 name-low, 281 B */
extern char stock_sprintf[]; /* 0x2df815 name-low, 43 B */
extern char stock_zui_callback_469cdc_0[]; /* 0x2dfbde name-low, 12 B */
extern char stock_zlib_inflate_blocks[]; /* 0x2e069e name-medium, 1476 B */
extern char stock_inflate_state_free[]; /* 0x2e0c62 name-low, 450 B */
extern char stock_inflate_dynamic_blocks_tail[]; /* 0x2e1054 name-medium, 820 B */
extern char stock_zlib_inflate_codes[]; /* 0x2e154a name-medium, 1217 B */
extern char stock_timer_alloc_slot[]; /* 0x2e3189 name-medium, 108 B */
extern char stock_strtol_reent_wrapper[]; /* 0x2e491a name-medium, 22 B */
extern char stock_cmpdi2[]; /* 0x2e4982 name-low, 28 B */
extern char stock_fixunssfdi[]; /* 0x2e4a37 name-low, 125 B */
extern char stock_floatdisf[]; /* 0x2e4ab4 name-high, 169 B */
extern char stock___fixunsdfdi[]; /* 0x2e4b5d name-low, 121 B */
extern char stock_libm_sin[]; /* 0x2e71ee name-low, 215 B */

#endif
