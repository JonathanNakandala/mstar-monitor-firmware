# Formats and encodings: notes for the code

How a firmware file is built (container, partition table, compression, checksums, menu text) is on the documentation site:
[The firmware file format](../../docs/architecture/file-format.md). Pictures and fonts are under
[Pictures](../../docs/osd/pictures.md) and [Fonts](../../docs/osd/fonts.md). Below is only what concerns the code.

Tags: [C] confirmed in bytes or a run of this project's code or tests, [I] inferred.
Modules: `mstarfw.core.containers` (image), `mstarfw.codecs.deflate`, `mstarfw.codecs.gzip133`, `mstarfw.codecs.resources`.

`assemble` rebuilds an image from the parts: it rewrites the table entries, the descriptor words (load end, end, trailer
position, CRC-32), the +0x114A length, and the trailer CRC-32. With nothing replaced it returns the original bytes [C]. After
a size change, later partitions move; whether the monitor's loader copes is not known (nothing was flashed).
`build_partition_blob` pads to the next multiple of 8, which can add no zero byte at all; the makers' files always have 1 to 8.

## The gzip 1.3.3 compressor

`mstarfw.codecs.gzip133` is an altered version of zlib (Rust, and Python for use without it) that gives the bytes of GNU gzip
1.3.3 at level 9: lazy matching, 32 KiB window, hash chains, max_chain 4096, block split every 4,096 symbols when the output is
under half the input, 32,767-symbol cap, gzip's Huffman heap order. It reproduces the application and every compressed
partition of a Dell UP2718Q image, an LG 28MQ780 image and 13 Dough images (123 streams) byte for byte, and 35 synthetic
inputs byte for byte against gzip itself [C].

One non-obvious detail [C]: in the last 259 bytes gzip's matcher compares up to 258 bytes past the end of the input, in the
stale 64 KiB window, and picks the candidate that matches most of that leftover (no `nice_match` clipping to the lookahead in
1.3.3). Dell 0111 and 0121 differ from every other implementation only in their last match's distance for this reason; the
tail path simulates the window.

| Stream | zlib reproduces the stock bytes? |
|---|---|
| Dell 0110, 0120 (23 bytes), 0820 | yes: level 9, memLevel 8 (0110 and 0120 also levels 4-9) [C] |
| Dell 0111, 0121 | no; zlib 9 gives the same size, 7,191 bytes, different bytes [C] |
| Dell 0112, 0122, 0810, 0880, application | no; closest sizes differ by +266, +191, +3, -762, +1,304 bytes (levels 5 to 9) [C] |
| LG, all 21 partition streams and the application | 0161, 0162, 0164 only (level 9) [C] |
| Dough 0110, 0111, 0120, 0121 | yes [C] |
| Dough 0112, 0122 | no (1,260 parameter sets) [C] |
| Dough application (13 images) | no: closest 343 bytes off [C] |

zlib level 9 splits blocks every 16,383 symbols; gzip 1.3.3 flushes at 32,767 symbols and also checks every 4,096 literals [C].

Replay (`deflate.replay`) is available for streams from other compressors, and zlib stays the encoder of `mstarfw replace`
(always `inflate(encode(y)) == y`); use `get("gzip133").encode` for bytes like the maker's.

## Resource containers

Every container parses and serialises to the identical bytes [C]. PNG conversion (8-bit RGBA) round trips exactly for all four
pixel formats [C, test].

## Encode for replacement

`BitmapContainer.replace(i, bitmap)` keeps width, height and format, so the container length and the offsets are
unchanged; `images.png_to_bitmap` converts a PNG of the right size. `containers.build_partition_blob` writes stream,
size, `BE EF`, padding and CRC-16 to a given slot length; `extract.replace_partition` writes a new image with the
table, descriptor and trailer fixed. The Dell image has a 264-character hex string after the partitions, probably a
signature [I]; `replace_partition` refuses unless `acknowledge_possible_signature` is passed, and never recomputes
it. Nothing here flashes or contacts a monitor.
