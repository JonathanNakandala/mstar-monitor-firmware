# Picture tables in the application

What the `mstarfw tables` commands find, how sure each finder is, and what the three real image families show. Tags: [C]
confirmed in bytes or a run, [I] inferred, [U] unknown. The machine-readable catalogue is
`src/mstarfw/data/picture_tables.json` (descriptors and Dell addresses, no table data); the code is `src/mstarfw/formats/tables/` (a package)
(finders, decode, compare), `tables_io.py` (CSV, JSON, .cube, .npy) and `tablescmd.py` (the CLI).

Everything comes from the inflated application only. Resource partitions hold pictures, strings and fonts, no picture
tables, and the Dough images have no such partitions [C]. The boot area, power-management code, partition 0109 and the HDCP key
region are never read.

## Address conventions

Run-time address = application file offset + 0x203800 on the Dell image [C]. The LG and Dough applications load at the same
0x200000 AEON base, but their tables sit at other offsets (the Dough gamma tables at 0x13C950 against the Dell 0x17E950), so the
run-time address printed for them is `offset + 0x203800` as a reporting convention, not a verified mapping [U]. Use the offset.
The `ln1p` and `exp` helper tables exist twice in the Dell and LG images (Dell file 0x169E78 and 0x20EAF0, the second being
RAM 0x4122F0); the first copy is reported and every copy is in the table note.

## Finder kinds and how far each can be trusted

| kind | what it needs | what it can find | what it misses |
|---|---|---|---|
| model-exact | a formula that reproduces every stored Dell entry | the table in any image that holds exactly it (gamma 1.8 to 2.6 and sRGB, three 513-point tone tables, `ln1p`, `exp`, the big exponential, the log table, the float YCbCr matrices, the three source-primaries records, the PQ segment edges) | a changed table. For the u32 models a fallback finds a copy that follows the model scaled by a global factor within 3 percent of full scale and calls it `structural`, `likely`; for the gamma family a fallback scan finds any monotone 0..16320 run |
| anchored | another table found first, and a fixed distance | de-gamma tables (the run after the gamma run), the small table after the log table, PQ mantissa/shift/counts around the edge table, the four pow helper tables (0x908 apart), the panel primaries, the preset matrices and six-axis records from the 72-byte Dell block | an image that moved the pieces apart |
| signature | the first 16 to 48 bytes of the Dell table (stored in the catalogue) and a structural check | LUT 1, nits-to-PQ, DLC curves, post LUT, select tables, overdrive, the ROM matrices, backlight curves, in any image that matches at the head | a table that starts differently, unless a structural scan exists (below) |
| structural | the shape only | LUT 1 (u32[512] monotone from 0 to a peak above 50000), overdrive (decoded diagonal equals the code in at least 28 of 32 checked cells), ROM matrices (18-byte records `a, g, 0, b, g, c, 0, g, d` with g in 1024, 1142, 1196), gamma tables (monotone u16[256], 0 to 16320), 4-aligned scaled copies of the tone and log tables | anything with no recognisable shape: the six-axis and preset blocks, the DLC and nits tables, post LUT, select tables |
| derived | the tables above | `pq_eotf_lut0`: the firmware's table PQ EOTF (rt 0x2b66f5) sampled at the 512-point HDR LUT 0 grid, checked to lie within 0.005 of ST 2084, otherwise reported as not found | |

`confidence`: `exact` = every entry equals a model or the head bytes matched and the structure holds; `likely` = structure or
anchor only; `ambiguous` = more than one hit or a guess (the short 16-byte DLC signatures, the Dell and Dough backlight
curves read from a generic 0..255 ramp). Ambiguity is reported, never hidden.

## Catalogue

Address columns are for the Dell UP2718Q application. "code only" means the value is built from instruction immediates or at
run time and no data table exists.

| id | group | type | count | scale | Dell run-time address | Dell application offset | finder | tag | what |
|---|---|---|---|---|---|---|---|---|---|
| `gamma_srgb` | gamma | u16 | 256 | 16320 | 0x382150 | 0x17E950 | gamma_family | [C] | Static scaler gamma (encode) table, sRGB OETF with the linear segment up to index 1 |
| `gamma_1.8` | gamma | u16 | 256 | 16320 | - | - | gamma_family | [C] | Static scaler gamma (encode) table, power 1/1.8 (Dough only) |
| `gamma_2.0` | gamma | u16 | 256 | 16320 | - | - | gamma_family | [C] | Static scaler gamma (encode) table, power 1/2.0 (Dough only) |
| `gamma_2.2` | gamma | u16 | 256 | 16320 | 0x382350 | 0x17EB50 | gamma_family | [C] | Static scaler gamma (encode) table, power 1/2.2 |
| `gamma_2.4` | gamma | u16 | 256 | 16320 | 0x382550 | 0x17ED50 | gamma_family | [C] | Static scaler gamma (encode) table, power 1/2.4 (exponent written 0.4166666) |
| `gamma_2.6` | gamma | u16 | 256 | 16320 | 0x382750 | 0x17EF50 | gamma_family | [C] | Static scaler gamma (encode) table, power 1/2.6 |
| `degamma_srgb` | gamma | u16 | 256 | 65280 | 0x382950 | 0x17F150 | gamma_family | [C] | Static scaler de-gamma (decode) table paired with gamma srgb |
| `degamma_1.8` | gamma | u16 | 256 | 65280 | - | - | gamma_family | [C] | Static scaler de-gamma (decode) table paired with gamma 1.8 |
| `degamma_2.0` | gamma | u16 | 256 | 65280 | - | - | gamma_family | [C] | Static scaler de-gamma (decode) table paired with gamma 2.0 |
| `degamma_2.2` | gamma | u16 | 256 | 65280 | 0x382B50 | 0x17F350 | gamma_family | [C] | Static scaler de-gamma (decode) table paired with gamma 2.2 |
| `degamma_2.4` | gamma | u16 | 256 | 65280 | 0x382D50 | 0x17F550 | gamma_family | [C] | Static scaler de-gamma (decode) table paired with gamma 2.4 |
| `degamma_2.6` | gamma | u16 | 256 | 65280 | 0x382F50 | 0x17F750 | gamma_family | [C] | Static scaler de-gamma (decode) table paired with gamma 2.6 |
| `gamma_extra` | gamma | u16 | 256 | 16320 | - | - | gamma_family | [C] | Further gamma tables in a gamma run (Dough V108 has a seventh: sRGB-like, exponent about 1/2.4, offset about 0.06, not sRGB and not BT.709) |
| `degamma_extra` | gamma | u16 | 256 | 65280 | - | - | gamma_family | [C] | Paired with gamma_extra |
| `tone_log100` | tone | u32 | 513 | 4294967296 | 0x410AE4 | 0x20D2E4 | model_exact | [C] | T_i = max(0, round(2^32 a F(i/512/a))), a = 1023/1024, F = (log10 u + 2) / 2 |
| `tone_log316` | tone | u32 | 513 | 4294967296 | 0x4112E8 | 0x20DAE8 | model_exact | [C] | T_i = max(0, round(2^32 a F(i/512/a))), a = 1023/1024, F = (log10 u + 2.5) / 2.5 |
| `tone_hlg` | tone | u32 | 513 | 4294967296 | 0x411AEC | 0x20E2EC | model_exact | [C] | T_i = max(0, round(2^32 a F(i/512/a))), a = 1023/1024, F = BT.2100 HLG OETF |
| `lut1_static` | hdr | u32 | 512 | 65535 | 0x36B6F0 | 0x167EF0 | signature | [C] | Static table written to the HDR LUT 1 (gamma) slot by 0x2b1c81 |
| `ln1p` | helper | u32 | 1025 | 65536 | 0x4122F0 | 0x20EAF0 | model_exact | [C] | u32 round(65536 ln(1 + i/1024)) |
| `exp` | helper | u32 | 2049 | 65536 | 0x414230 | 0x210A30 | model_exact | [C] | u32 round(65536 exp(i/2048)), x in 0..1 |
| `big_exp` | helper | u32 | 65617 | 4294967295 | 0x423310 | 0x21FB10 | model_exact | [C] | round((2^32-1) exp(-x)) on an octave-widening grid (segments 32768 halving to 16, then 8 and 4), x from 0 to 23 |
| `log_table` | helper | u32 | 1249 | 4194304 | 0x463454 | 0x25FC54 | model_exact | [C] | entry 0 = 0xFFFFFFFF, then round(2^22 ln(65536/x)) on an octave-widening grid |
| `small_table` | helper | u32 | 514 | 1 | 0x4647D8 | 0x260FD8 | anchor_small_table | [C] | 0, 1, then t[0..511] = 0, 12, 24 ... 511, a monotone concave index into a 16-bit curve sampled at 512 non-uniform points |
| `pq_eotf_shift` | pq | u16 | 705 | 1 | 0x36CAF0 | 0x1692F0 | pq_block | [C] | shift s of the PQ EOTF table (value = m << s, interpolated) |
| `pq_eotf_mantissa` | pq | u16 | 705 | 65535 | 0x36D072 | 0x169872 | pq_block | [C] | mantissa m of the PQ EOTF table |
| `pq_segment_edges` | pq | u32 | 17 | 1 | 0x36D5F4 | 0x169DF4 | pq_block | [C] | 0, 1, 3, 7 ... 65535 (2^k - 1) |
| `pq_segment_counts` | pq | u32 | 16 | 1 | 0x36D638 | 0x169E38 | pq_block | [C] | points per segment of the 512-point HDR LUT 0 (de-gamma slot) |
| `pq_eotf_lut0` | pq | u32 | - | 4293918720 | - | - | pq_block | [C] | fw_pq(x) of the mantissa and shift tables at the codes of the 512-point grid, x up to 0xFF00 (full code) |
| `nits_to_pq` | pq | u16 | 256 | 1023 | 0x4006B6 | 0x1FCEB6 | signature | [I] | u16 table read by rt 0x2b6c1b: index (nits*2+0x46)&0xFF below 10 nits, then three piecewise-linear segments |
| `pow_exp_oetf` | helper | u16 | 386 | 65535 | 0x3772B8 | 0x173AB8 | pow_block | [I] | exp table of fw_pow for the OETF (rt 0x2b65de / 0x2b6798) |
| `pow_log_oetf` | helper | u32 | 385 | 1048576 | 0x3775BC | 0x173DBC | pow_block | [I] | log table of fw_pow for the OETF (rt 0x2b65de / 0x2b6798) |
| `pow_exp_knee` | helper | u16 | 386 | 65535 | 0x377BC0 | 0x1743C0 | pow_block | [I] | exp table of fw_pow for the knee (rt 0x2b65de / 0x2b6798) |
| `pow_log_knee` | helper | u32 | 385 | 1048576 | 0x377EC4 | 0x1746C4 | pow_block | [I] | log table of fw_pow for the knee (rt 0x2b65de / 0x2b6798) |
| `dlc16_lift` | backlight | u8 | 16 | 255 | 0x363374 | 0x15FB74 | signature | [I] | 16-point luma curve, read as the Smart HDR Normal curve |
| `dlc16_default` | backlight | u8 | 16 | 255 | 0x40F1B4 | 0x20B9B4 | signature | [I] | 16-point luma curve, image default |
| `fald_identity` | backlight | u8 | 256 | 255 | 0x3BCEEC | 0x1B96EC | fald | [C] | Backlight zone curve (not a pixel curve): input curve 0 of the zone-backlight chain, identity ramp 0..255 |
| `fald_vivid_output` | backlight | u8 | 256 | 255 | 0x3BCFEC | 0x1B97EC | fald | [C] | Backlight zone curve (not a pixel curve): zone backlight output curve, Smart HDR Vivid |
| `fald_normal_output` | backlight | u8 | 256 | 255 | 0x3BD0EC | 0x1B98EC | fald | [C] | Backlight zone curve (not a pixel curve): zone backlight output curve 2, Smart HDR Normal (rises 12, 25, 51, 120, 179, 205, 255 at 16, 32, 6 |
| `fald_test_image_input` | backlight | u8 | 256 | 255 | 0x3BC7EC | 0x1B8FEC | fald | [I] | Backlight zone curve (not a pixel curve): zone backlight input curve for the test image |
| `overdrive_grid` | overdrive | u8 | 1056 (33x32) | 255 | 0x3BEAB0 | 0x1BB2B0 | overdrive | [C] | 1056 stored bytes in four banks, each XORed with its key byte |
| `vivid_post_lut` | gamma | u8 | 320 (3x256) | 16383 | 0x382004 | 0x17E804 | signature | [I] | 320 packed bytes (five bytes per four entries) unpacked as rt 0x207906 does |
| `select_table` | gamma | u16 | 9 x 256 | 16383 | 0x3E4DF8 | 0x1E15F8 | signature | [C] | Three sets chosen by settings byte 0x1cec (pointers at RAM 0x3e6500), loaded by 0x26ae35 |
| `ycc_set` | matrix | f32 | 16 x 9 | 1 | 0x40EF98 | 0x20B798 | ycc | [C] | 0 identity |
| `rom_csc` | matrix | s16 | 10 x 9 | 1024 | 0x400570 | 0x1FCD70 | rom_csc | [C] | Window matrix ROM tables, columns Cr, Y, Cb |
| `preset_matrix_standard` | matrix | s16 | 9 (3x3) | 1024 | 0x3E03B8 | 0x1DCBB8 | preset_block | [C] | One stage of the composed 3x3 matrix for the Standard preset (identity) |
| `preset_matrix_game` | matrix | s16 | 9 (3x3) | 1024 | 0x3E0438 | 0x1DCC38 | preset_block | [C] | One stage of the composed 3x3 matrix for the Game preset |
| `preset_matrix_movie` | matrix | s16 | 9 (3x3) | 1024 | 0x3E0478 | 0x1DCC78 | preset_block | [C] | One stage of the composed 3x3 matrix for the Movie preset |
| `six_axis_other` | preset | u8 | 18 (3x6) | 1 | 0x3E0370 | 0x1DCB70 | preset_block | [I] | Three six-channel blocks written by 0x26af6a (zeros, 50 x 6, then zeros or 32 x 6) |
| `six_axis_movie` | preset | u8 | 18 (3x6) | 1 | 0x3E0394 | 0x1DCB94 | preset_block | [I] | Three six-channel blocks written by 0x26af6a (zeros, 50 x 6, then zeros or 32 x 6) |
| `six_axis_game` | preset | u8 | 18 (3x6) | 1 | 0x3E03A6 | 0x1DCBA6 | preset_block | [I] | Three six-channel blocks written by 0x26af6a (zeros, 50 x 6, then zeros or 32 x 6) |
| `gamut_srgb` | matrix | f32 | 8 (4x2) | 1 | 0x36B1B4 | 0x1679B4 | gamut | [C] | Source primaries record: a flag (u32 1 in the Dell image, one byte 01 in the LG and Dough images) then Rx Ry Gx Gy Bx By Wx Wy float32 |
| `gamut_bt2020` | matrix | f32 | 8 (4x2) | 1 | 0x36B1D8 | 0x1679D8 | gamut | [C] | Source primaries record: a flag (u32 1 in the Dell image, one byte 01 in the LG and Dough images) then Rx Ry Gx Gy Bx By Wx Wy float32 |
| `gamut_adobergb` | matrix | f32 | 8 (4x2) | 1 | 0x36B1FC | 0x1679FC | gamut | [C] | Source primaries record: a flag (u32 1 in the Dell image, one byte 01 in the LG and Dough images) then Rx Ry Gx Gy Bx By Wx Wy float32 |
| `gamut_panel` | matrix | f32 | 8 (4x2) | 1 | 0x400660 | 0x1FCE60 | gamut | [C] | Panel primaries and white used as the destination of the HDR gamut matrix |
| `color_settings_reset_defaults` | preset | code | - | 1 | - | - | code only | [C] | Gains 0xDB (219), offsets 50, hue 50, saturation 50, contrast 0x4b (75), preset to Standard |
| `brightness_contrast_curves` | backlight | code | - | 1 | - | - | code only | [C] | Piecewise-linear OSD to gain/backlight maps (contrast 25 -> 68, 75 -> 128, 100 -> 142 |
| `hdr_3d_lut` | hdr | generated | - | 1 | - | - | code only | [C] | Stored in the program as a grid that changes nothing (4,913 points and padding); this tool does not extract it. What is built at run time (rt 0x2b8dcd) is the list in DRAM that hands it to the chip |
| `hdr_lut0_lut2` | hdr | generated | - | 1 | - | - | code only | [C] | Generated at run time (LUT 0 from the PQ tables above, LUT 2 by the knee generator 0x2b3664) |

## What the three families show (15 images)

Dell UP2718Q (79 of 88 catalogue ids found), LG 28MQ780 V3.3.0 (72), and the 13 distinct Dough MStar images: ES07D02 101 and Beta01
r1167, ES07D03 102a, 104, 105, 106, 107, 108, Beta01 r1149, Beta02 r1169, Beta03 r1169-E771, ES07DC9 100 and 101 (66 each) [C].

* [C] Almost every picture table is byte-identical across Dell, LG and all Dough images: the three 513-point tone tables
  (including the BT.2100 HLG one), the sRGB, 2.2, 2.4 and 2.6 gamma and de-gamma tables, the PQ edge, count, mantissa and
  shift tables (and so the derived PQ LUT 0, 9.1e-4 of 10000 nit from ST 2084 on all of them), LUT 1, the 15 float YCbCr
  matrices, the ten ROM matrices, the three source-primaries records, the 1056-byte overdrive block, the math helpers
  (`ln1p`, `exp`, the big exponential, the log table), the post LUT, the DLC curves and the pow helper tables. They are the
  SDK or build library, not tuned per product. In particular the overdrive grid is the same bytes in the Dell, the LG and all
  15 images; the panel-specific overdrive therefore is not in this block, or this block is a default [I].
* [C] Differences between families, and what the compare command reports:
  * Dough has seven gamma and seven de-gamma tables where the Dell and LG have four: an extra pair at power 1.8 and 2.0
    (exact power laws, max 3e-5 of full scale) and a seventh, sRGB-like table (nearest fit: exponent 1/2.4, offset about 0.06,
    slope about 11.6; not sRGB, not BT.709; the de-gamma partner is x^2.2-like) at Dough V108 offsets 0x13D550 and 0x13E350 [C
    values, I identity]. They are identical in all 13 Dough images.
  * LG and Dough carry a 16th float matrix (a diagonal 1.168 = 1023/876 limited-range gain identity); the Dell block has 15
    sets and ends where the DLC default curve begins [C].
  * The panel primaries record (the destination of the HDR gamut matrix): Dell (0.6674, 0.3163), (0.2573, 0.6993),
    (0.1445, 0.0643), white (0.3066, 0.3253); LG (0.6827, 0.3121), (0.2505, 0.6945), (0.1526, 0.0537), white (0.3031,
    0.3231); max difference 0.0153 in xy. Both are nearest to DCI-P3 (D65), within 0.0126 (Dell) and 0.0145 (LG). Not found
    in any Dough image [C values, U where Dough keeps it].
  * The LG "Normal" zone-backlight output curve differs from the Dell (LG 4, 37, 72, 142, 255 at inputs 1, 16, 32, 64, 128
    against Dell 0, 12, 25, 51, 120 at 16, 32, 64, 128 ...); read at the Dell offset from a 0..255 ramp, so `ambiguous`.
    The Vivid and test-input curves match the Dell head bytes in the LG image; in Dough only the test-input curve matches [C].
  * The select tables (9 x u16[256]) exist in the Dell and LG, not in any Dough image [C by head-byte search].
  * Dell-only: six-axis defaults, preset matrices, `dlc16_lift`, the small sampling-index table; none was found in LG or Dough
    (the finders there need the Dell neighbourhood, so "not found" is "not found by this finder" [I]).
* [C] The overdrive block appears twice in every Dough image (identical bytes, the second copy 75 to 89 KB after the first) and once in the Dell and LG.

## Not found, and why

* `color_settings_reset` defaults and the brightness and contrast curves are instruction immediates (0xDB gains, 50 for
  offsets, hue and saturation; contrast 25 to 68, 75 to 128, 100 to 142): no data table, listed as "code only" [C].
* The HDR 3D LUT (4944 entries) and HDR LUT 0 and LUT 2 are generated at run time. `pq_eotf_lut0` is the derived LUT 0
  (static tables plus the firmware's lookup rule); LUT 2 depends on the knee generator in code and is not produced here [C].
* The four pow helper tables and `nits_to_pq` have sizes inferred from address gaps and index ranges (386 u16, 385 u32, 256 u16)
  [I]; the `small_table` generator is unknown [U].
* The ST 2084 curve itself is not a stored table: the firmware stores a mantissa and shift table and interpolates (rt 0x2b66f5),
  and a log/exp pair for the inverse; `pq_eotf_lut0` is the stored form made readable, not an exact PQ table.
* LUT 1 is not PQ [C]; its input grid and purpose stay [U].
* Dough: no panel primaries, six-axis or preset records, DLC lift curve, select tables, backlight Vivid/Normal curves found.
  The Dough images were compared by content; the byte runs shared with the Dell (169 runs, 945,044 B, 39.0 percent of the application) contain the tone tables, the helpers, the PQ edge and count tables and the YCbCr block; the other
  tables are identical but sit in shorter shared runs [C offsets].
* Nothing was decoded from EEPROM: the final per-channel LUT and the 3x3 matrices of the CAL slots are in the unit's EEPROM,
  not in the firmware [C].

## Output formats

* CSV, one file per table: `index,input_fraction,raw_<type>,value_<units>[,reference_value]` for curves (the first line is the
  header; the full units string is in the JSON); `row,column,raw_<type>,value_<units>` for matrices; the overdrive grid adds
  `previous_code`, `current_code`.
* JSON (`schema_version` 1, `kind` `mstarfw.picture_table`): id, title, dtype, shape, scale, units, source (application
  offset, run-time address, finder, confidence, note, image sha256), `raw`, `values`, `inputs` for non-uniform curves,
  `reference` (name, values, max abs deviation) where a standard applies, `interpretation` (nearest standard matrix or
  primaries, max deviation, white point) and `matrix`.
* `.cube` (Adobe/Resolve 1D): curves with values in 0..1, one value copied to R, G and B; `pq_eotf_lut0` is resampled to 4096
  points. A 3D writer and reader exist (`tables_io.cube_3d`, `read_cube`) and are tested, but the application holds no static
  3D LUT, so `extract --format cube` writes 1D files only and lists refused tables (matrices, helpers above 1.0) in
  `manifest.json` under `skipped`.
* `.npy` (format 1.0, little endian): `<id>.npy` values as float64 and `<id>.raw.npy` stored integers (floats for f32 tables).
* `references/`: `pq_eotf_st2084`, `pq_inverse_eotf_st2084`, `hlg_oetf_bt2100`, `srgb_oetf`, `srgb_eotf`, `bt709_oetf` as CSV
  (and `.cube` with `--format cube`), 4096 points, to plot a table against its ideal. `pq_eotf_lut0` compares against ST 2084
  at its own grid; `tone_hlg` against the unscaled BT.2100 OETF (the table is that curve times 1023/1024 of 2^32, so the
  reported deviation is 8e-4); gamma and de-gamma tables against the power law or sRGB function of their name (the stored
  sRGB table treats index 1 as linear, hence 8e-4).
* Matrices: JSON `matrix` plus `interpretation`. YCbCr sets are matched to the nearest of BT.601, BT.709 and BT.2020, limited or
  full, YCbCr to RGB or RGB to YCbCr (columns Cr, Y, Cb as the firmware stores them), with the maximum deviation (3e-4 to 6e-4
  for the Dell sets); the primaries records give the nearest of BT.709/sRGB, BT.2020, DCI-P3 (D65) and Adobe RGB and the
  white point (the AdobeRGB record is 0.054 off because it stores Bx,By = 0.15, 0.006).
