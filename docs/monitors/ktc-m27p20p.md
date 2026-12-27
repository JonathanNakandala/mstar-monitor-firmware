# KTC M27P20P

The KTC M27P20P is a 27-inch 4K monitor with 576 backlight zones and an MStar MST9U4 scaler chip. Its firmware can be unpacked, read and
run in the emulator, menus included.

It is nearly the same program as the [Cooler Master GP27U](cooler-master-gp27u.md)'s, and close to the Dell UP2718Q's. That makes it the
best second monitor to work on.

## Chip and parts

| Part | What is known |
|---|---|
| Scaler | MStar MST9U4 (code) |
| Panel | Text in the firmware: `K270WD-UT1000Q1` (code) |
| Input chip | A separate chip in front of the scaler; [its program](../other-monitors.md#partition-010f) is part of the update (inferred) |
| Flash chip, USB hub, LED drivers | Not known |

## Firmware

| Version | Size | SHA-256 |
|---|---|---|
| M2720 2.0.3A | 1,989,724 bytes | `e1c8ae48a9ada8dab79087be8cb0e330dadf64f13f12fc88fa4e4bef5535e519` |

No [signature](../signatures.md) was found: the file and the start-up code use checksums only (code). The menus point to an update from a USB stick (inferred).

## In the emulator

| Part | State |
|---|---|
| Start and main loop | Works |
| Buttons and menu | Work: input, game assist and KVM menus were drawn. The main menu was not reached in that run |
| Control messages | Standard brightness is answered |
| Video source | DisplayPort 4K 60 Hz and HDMI are accepted. HDR is not modelled |
| Standby | The standby processor's own program runs too |

**A monitor that has never had a signal stays awake** (emulator, so what a real one does is inferred). Out of the box, or after a factory
reset, the firmware shows a screen other than "No signal" and starts no countdown to standby until a source has been seen once. What that
screen looks like is not known.

**Let a new run pass 30,000 ticks before the first control message** (emulator). About 15,000 ticks after the start, or 18,000 with a
source, the firmware has a step that talks to the second chip. If it handled any control message before that, the step times out and the
program stops on purpose, in a jump to itself: the run ends as "stuck". [Why is not known](../open-questions/other-monitors.md#why-does-an-early-control-message-stop-the-ktc).
`emu ddc` waits long enough by itself.

**Brightness by message is not a percentage** (code, emulator). The answer gives 197 as the highest value, a number written in the program,
and the stored level as the current one. It does so while a bit in the firmware's settings is set, as it is after a start, with an empty
settings memory too. A value set as 40 is read back as 39. A program should read the highest value and scale to it.

## Local dimming

576 zones, 32 by 18, from picture statistics of 128 by 72 (code). The settings for how fast zones change are rise 64, fall 246 (code). The
fades are [faster than the Dell's](../chip/backlight.md).

## Menus and languages

* Main menu: Input, Display, Color, Gaming Setup, Advanced Settings, System Set (code).
* 21 tables of text. Among the languages: English, Simplified and Traditional Chinese, Korean, Japanese, Spanish, French, German,
  Italian and one in Cyrillic (code).
* The game assist menu has Crosshair, Timer and FPS Counter (code). That menu was drawn in the emulator, the crosshair itself was not.
  [How such a thing is drawn](../osd/drawing.md#a-crosshair).
* The menu is made of [character cells](../osd/approaches.md#character-cells), not of drawn pictures as on the Dell (code).
* The texts `3Win` and `4Win` are most likely left over from another product (inferred):
  [why](../chip/windows.md#the-ktcs-three-and-four-window-texts).
* The texts suggest gamma choices from 1.8 to 2.6, four overdrive levels, dynamic contrast, sound, KVM, USB-C and lighting (inferred).

## What the firmware tool does

`identify`, `check`, `extract`, `fald info` and `app-strings` work. Menu text can be exported, changed and
[put back into a copy](../osd/changing.md). Byte patches are refused until somebody has reviewed the board.

59 of the 61 picture tables that this firmware and the Dell's both have are identical, the overdrive table among them. The two that differ
are output curves for local dimming (code). So much of the difference is in settings and menu rows, not in the picture code.

## Not known

* The flash chip, and how it can be reached from outside.
* Whether the monitor sends the picture to the panel in two halves, as the code suggests.
* What the buttons on the case are: the emulator knows most keys by number only.

> [!WARNING]
> The factory messages of this firmware can erase and program flash (code). Do not send them to a real monitor.

## Best next step

Reach the main menu in the emulator and give the keys their names. Then review which areas may be changed, so that
[patches](../tools/first-patch.md) can be tried on a copy.
