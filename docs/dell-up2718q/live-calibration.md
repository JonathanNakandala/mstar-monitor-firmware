# Live calibration

Live calibration adjusts the monitor's HDR colour data **in its working memory, over the USB cable**, while a colorimeter
reads the screen. Nothing is written to flash or to the settings memory, so the result is gone at power-off (keeping it is a
[separate step](stored-calibration.md)). It needs the
[custom firmware](custom-firmware.md) copy with live calibration. The results are under [Calibration](calibration.md).

## The loop

```mermaid
flowchart TD
    SHOW["Computer shows a patch"]
    READ["Colorimeter reads it"]
    FIT["After a round of patches:<br/>work out new data"]
    SEND["Send it over DDC/CI"]
    CHECK["Monitor checks it<br/>(checksum and value ranges)"]
    USE["Monitor uses it in place of<br/>stock's data"]
    FINAL["Check with colours the round<br/>did not use"]
    SHOW --> READ --> SHOW
    READ --> FIT --> SEND --> CHECK --> USE --> SHOW
    FIT -- "passes or stops improving" --> FINAL
```

A round is 38 patches, 16 greys, 20 colours and a white before and after. It stops when the pass marks are met, when a
round stops helping, or after a set number of corrections. A run with one correction took about 9 minutes (seen, with a
round of about 46 patches).

The final check draws new colours each time, so two runs' averages can differ by about 0.5 from the draw alone (computed);
`--check-seed` repeats a draw. The 38-patch round and the changing check colours have **not been run on the monitor**.

## What can be changed

| Data | What it does | Where in the [pipeline](picture-pipelines.md) |
|---|---|---|
| A curve on the PQ signal | Sets the grey steps and the upper limit | Into the first table |
| A 3 x 3 colour matrix | Mixes red, green and blue | Step 5 |
| Three final tables | Bend each channel | Step 8 |
| Two switches: six-colour block off, colour strength | Change how colours mix | Steps 2 and 3 |

The installed build also takes a [3D table](colour-table.md) for each Reference mode, and a matrix and a curve for
Pleasing. Sending all three modes with both tables took 3 min 17 s (seen).

The switches matter: with stock settings red + green + blue gave about 1.6 times the light of white; with less colour
strength and the six-colour block off, about 1.26 (measured; 1.0 is ideal). Most of that gain comes from the strength.
Switching the block off leaves one stage fewer for the model to describe. The installed copy keeps the two switches with
the calibration data and sets them again each time stock reloads its HDR tables. In Pleasing, colour strength dims the
whole picture instead, so it is left alone there.

## Arming and safety

* It is locked after every start. It is unlocked at the monitor: **hold SELECT for 3 seconds** on Custom > Live calibration.
* It locks itself after 30 minutes without a message, after 8 hours, at power-off, and when Custom features are turned off.
* While unlocked the computer can also read and set the menu's HDR rows. It cannot change Dell's saved settings: a mode
  that would need a different Smart HDR setting is refused.
* Data that fails a check is not used, and what was in force stays.
* The computer asks the monitor every few patches whether the data is still there. If the monitor restarted, the readings
  since the last good answer are thrown away.
* The tool only prints what it would do unless run with `--execute`.

## What the readings showed about the source

At the brightness setting used, the Mac sent about **twice** the light level that was asked for (inferred from the
readings). The likely reason: macOS treats 100 cd/m2 in an HDR picture as ordinary white, and records this monitor's
ordinary white as 200 cd/m2 (the 200 is seen in the Mac's own records; the rest is inferred). Every target allows for
that. Another computer, or another brightness setting, can differ, so a calibration made
with one source has not been shown to hold for another.

## The model

The monitor's stages do not add light simply, so the tool keeps a model of them, fitted to several hundred readings. The
order of the stages in that model is inferred from how well it fits, not read from the chip. It misses a reading by 2.4
[delta E ITP](../glossary.md) on average, and a run it has not seen by 3.3 (computed).

The tool is `calibration/liveloop/`; its `README.md` has the commands and options.
[Calibration tools](../tools/calibration-tools.md) explains how the programs work and how to run them.
