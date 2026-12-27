/* Records of the firmware, as far as the functions that use them show it. Included in stock_up2718q.h by gen_stock.py.
 * `f_0xNN` is the field at offset 0xNN; a comment says what is known about it. */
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
