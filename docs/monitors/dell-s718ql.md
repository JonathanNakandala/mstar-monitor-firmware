# Dell S718QL

The Dell S718QL is a laser projector, not a monitor, with an older, related scaler chip, the MStar MST9U3. Its firmware, M0R005 and
M0R006, can be unpacked and starts in the emulator.

It shows that the same tools reach further than monitors.

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U3 (code) |
| Light engine | Not looked at; the emulator does not know it |
| Other processors | Five more, for the light engine, power, network and wireless display ([another owner's notes](https://github.com/joshado/s718ql-firmware-patch), not checked here) |

## Firmware

| Version | Size | SHA-256 |
|---|---|---|
| M0R005 (`MERGE.BIN`) | 1,473,068 bytes | `0e752afa54400c0a599dfd9c1638ac4a8aff93ac5210f2b9204c5285bb5a94e9` |
| M0R006 (`MERGE.bin`) | 1,486,260 bytes | `f5d3d10947049f970ce98cb253667dd9f312397d8efa186b41013e46b4ce48c4` |
| M0R006 (package, `.zip`) | 283,404,040 bytes | `03e7480f12016fee8fd0ad3dbd538250fc503165036e154e7a6087c10735b04a` |

The version is not in either file. The [project of another owner](../other-work/dell-s718ql.md) names the SHA-256 of the file in Dell's package M0R005, and it is this one.
[Dell offers](../firmwares.md#the-makers-pages) the newer M0R006 too. Its two SHA-256 values were computed from one download and not compared with Dell's published value.

| M0R006 against M0R005 | |
|---|---|
| Build date in the main program | January 28, 2019, not October 29, 2018 |
| Main program | 4,808 bytes larger when unpacked (1,583,144 bytes) |
| Pictures (partitions `c500` and `c100`) and boot area | The same |
| Standby processor's area | Different. Not looked into |
| Partition `0107` | Not compared |

The [other owner's change](../other-work/dell-s718ql.md) does not fit M0R006 as it is: one of the two places it changes has moved.

The [board file](../tools/boards.md) holds the addresses of both versions and picks them by the file. Each address of M0R006 was found by the
instructions of the same routine in M0R005, which occur once in each program (code).

No [signature](../signatures.md) was found in the file (code). The update comes from a USB disk: the program looks for the files
`Merge.bin`, `Merge2.bin` and `AP.bin` (code). The main
program is loaded at `0x180000`, not where the monitors have it (code).

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works with both versions. Without a signal, the page "no signal" comes up by itself, seen as a number in memory: there is no picture |
| Buttons, menu, messages, video source | Not wired up |

## Local dimming

No settings for it were found.

## Menus and languages

Dell's logo is a JPEG file (code). Texts are numbers for the characters of its font: `01` is a space, `0C` to `15` are 0 to 9, `1A` to `33` are A to Z,
`34` to `4D` are a to z, and `00` ends the text. This was worked out by the [project of another owner](../other-work/dell-s718ql.md) and checked here on two texts (code).

[`mstarfw app-strings menu`](../tools/inspecting.md) finds the tables of menu text in the main program (code):

| Version | Tables | Languages in each |
|---|---|---|
| M0R005 | 48 | 6 |
| M0R006 | 44 | 10 |

The tool does not know this font yet, so it prints wrong letters for these texts. The addresses it prints are right: they count from `0x180000`.

## What the firmware tool does

`identify`, `check` and `extract` work, and packing again gives the same file. Byte patches are refused.

## Not known

* How the scaler controls the light engine.

## Other people's work

An owner made the blue "no signal" screen black: [what they did, and the fault in the emulator](../other-work/dell-s718ql.md).

## Best next step

Find the code that handles a button press, and wire it up in the [board file](../tools/boards.md).
