# Firmware families: Dell, Dough, LG, KTC, Cooler Master

Tags: [C] confirmed in bytes or by a run of this project's code, [I] inferred, [U] unknown. The numbers come from
`mstarfw matrix`.

All five are MStar MST9U4 scaler images in one container layout (descriptor, prefix, `BININFO` table, deflate
application, partitions, CRC-32 trailer) [C]. They differ in generation, product and how much is in the file.

| | Dell UP2718Q | Dough ES07D03 v108 | LG 28MQ780 | KTC M27P20 Pro | Cooler Master GP27U |
|---|---|---|---|---|---|
| Image kind | 16 MiB flash dump | update package | update package | update package | update package (file is a "full dump" of 2 MB, ends at the trailer) |
| Boot compile stamp | Apr 14 2017 | Oct 30 2020 | Dec 3 2020 | Nov 15 2018 | Nov 15 2018 |
| 8051 PM stamps | none found | none found | Dec 17 2021 (bank 2) | Mar 28 2023 (bank 2) | Mar 14 2023 (bank 2) |
| Factory date / version text | 20171114 | - | - | 20221202, `FW/ M2720 2.0.3A` | 20240426, `FW/ V1.45` |
| Signature-like string after trailer | 264 hex characters | none | none | none | none |
| Secure R2 partition | 0109 | 0109 | 0109 | none | none (raw `010f` is code and EDID templates) |
| OSD text | `0820` (8 languages) plus coded tables in the application | not in partitions | 20 fonts, strings not read | factory menu in coded text; user menu [U] | the same as KTC |
| OSD bitmaps | `0810`, logo `0880` | not in partitions | - | not in partitions | not in partitions |
| Fonts | 32x32 2 bpp, 959 + 667 glyphs | tNoF 18x18 1 bpp, 228 + 303 | many | the same as Dough | the same as Dough |
| DDC capability family word | none (`model(UP2718Q)`) | `EVE` | `MStar` (`model(WK95U)`) | `MStar` | `MStar` |
| Vendor VCP codes advertised | E0, E1, E2, E4, E5, E7..EA, F0..F2 | E0, E1, E2, E4, E5, E7..E9 | none | none | none |
| Application shared with the Dell | - | 37.7% | 39.0% | 37.6% | 37.6% |

How they relate [I]: KTC and Cooler Master are one code line (58% of the application is identical, the boot code is byte
identical, panel `K270WD-UT1000Q1` against `Q2`); they were built from the
Nov 2018 SDK. Dough is the Oct 2020 SDK and shares 51-53% of its application with both. The Dell (Apr 2017 SDK) shares
about 38% with all of them. The Dell's vendor handlers (calibration sub-codes of F0/F1, VCP codes E0..F2) are Dell code. The DDC/CI opcodes F0, F1 and CC
exist in all five applications, but the KTC, GP27U, Dough and LG route them to the MStar SDK's own vendor sub-command
table (39 sub-commands; LG 33), not to the Dell's table; the Dough images also advertise and handle their own VCP codes E0..E9.

## Where the OSD text is

- Dell: UTF-16LE string container in `0820` (8 languages x 334 strings) [C], read by `mstarfw strings`.
- KTC and Cooler Master: no string partition. The application holds one coded table for the factory menu: single-byte
  codes, NUL between strings, 1..10 digits, 0x20..0x39 `A`..`Z`, 0x3A..0x53 `a`..`z`, 0x0F a space [C]; the same
  codes draw 12x18 run-length glyphs from a 66-glyph table in the application [C, digits and letters read by eye].
  The Dell application also holds such tables in several languages (German, Spanish, French words read); the scan returns 123 candidate runs, some of them false positives [I].
- KTC and Cooler Master user menu [C]: per-language blobs in the application. A "language table" is an array of 8-byte
  records `{pointer, length}` (blobs contiguous, one record per language, one table per menu page: 21 in the KTC, 16 in the
  GP27U). A blob is NUL-separated strings of glyph indices into a shared proportional glyph store (12x18 run-length rows,
  `u16` offset array T1 plus word stream W; 1,068 glyphs in the KTC, 1,232 in the GP27U); `0xFF NN` selects page NN (glyph =
  256 * NN + byte). Page 0 is Latin, Turkish and Cyrillic letters and simplified-Chinese words; the higher pages hold the
  CJK glyphs. Language positions seen [I, by reading rendered text]: en, zh-Hans, zh-Hant, ko, ja, es, fr, de, it (KTC, 9;
  some pages carry a Dutch or Cyrillic column instead of es/fr, and the language-name popup lists English, SChinese,
  Korean, Francais, TChinese, Dutch, Japanese) and, in the GP27U (12), vi, ru, fi after those. Unicode values of the CJK
  glyphs are not recorded [U]; `app-strings menu-glyphs` renders any string as bitmap art. Dough uses the same record layout
  with a different alphabet [U]; the Dell and LG use a flash string container.

Use `mstarfw app-strings list FILE`, `app-strings menu FILE`, `app-strings menu-export`, `app-strings menu-glyphs`,
`mstarfw edid FILE`, and `mstarfw matrix ... --report FILE.md`.

## Which Dough packages hold an MStar image

| Models | Image inside | Chip |
|---|---|---|
| ES07D02, ES07D03, ES07DC9 | `.bin`, 1.34 to 2.07 MB | MStar [C: partition table, descriptor and every checksum] |
| ES07E2D, ES07E2F | `.bin`, 1,376,256 bytes | not MStar: no partition table [C]; chip [U] |
| ES07E91, EF5, EFB, EFE | `.bin`, 1,638,400 bytes | not MStar: Realtek, string `RTD2739LUF-M32E` [C] |
| USB hub updates | an updater program only | no scaler image |

## How an image is recognised as this family

By the partition table's mark and the descriptor in front of it: see
[How to find the parts](../../docs/architecture/file-format.md#how-to-find-the-parts-in-an-unknown-file).
