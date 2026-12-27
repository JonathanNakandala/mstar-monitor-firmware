# Before and after

What Dell's firmware does, what this project changed, and what the monitor does now. State on 2026-12-27, on one Dell UP2718Q running
menu version **C4**.

| Checked | Meaning |
|---|---|
| **Measured** | Read with a colorimeter on the monitor |
| **Seen** | Used on the monitor and seen to work |
| **Emulator** | Installed, but only tried in the [emulator](../tools/emulator.md) |

Dell's own program in flash is unchanged except for one start-up check and the loader. The rest is put in place in memory, 30 seconds or
more after power-on. Press **Exit** in that time and the monitor stays stock until the next start.

## HDR picture

| | Before (Dell) | Now | Checked |
|---|---|---|---|
| Modes | Smart HDR: Off, Normal, Vivid | The same, plus [Reference, Reference zoned and Pleasing](hdr-modes.md) | Measured |
| At power-on | Dell's HDR | Reference, for HDR signals | Seen |
| Choosing a mode | Smart HDR menu | **Custom > HDR** opens a list; "(on)" marks the one in use | Seen |
| White at different sizes | The same white reads 357 to 1,018 cd/m2 in HDR Normal | Reference: the same from 2 % to 100 % of the screen, within 0.5 % (read at about 200 cd/m2) | Measured |
| Brightest highlights | Vivid: 1.3 to 2.9 times brighter than the signal asks, then clipped | Pleasing: keeps part of that boost, and bends gently from about 660 cd/m2 | Measured |
| HLG video | Read as if it were PQ, so far too bright | An option reads it correctly | Emulator |
| Limited-range RGB | Ignored in HDR | Expanded, as in SDR. That Dell is wrong here is inferred | Emulator |
| Evenness correction | Off in HDR | Can stay on | Emulator |

### Accuracy

Errors are delta E ITP, *average / worst*; lower is better. The test colours differ between rows, so compare them roughly. Conditions
are under [Calibration](calibration.md), which also gives the stock modes for all test colours, those the panel cannot show included.

| Mode | Greys | Colours | Peak white | Black |
|---|---|---|---|---|
| Before: HDR Normal | 21 / 29 | 29 / 67 | 855 cd/m2 | not listed |
| Before: HDR Vivid | 63 / 77 | 79 / 100 | 1,057 cd/m2 | not listed |
| **Now: Reference** | **0.8 / 1.1** | **1.8 / 3.5** | about 330 cd/m2 | 0.38 cd/m2 |
| **Now: Reference zoned** | **1.9 / 5.4** | **3.5 / 8.1** | limited to about 850 cd/m2 | 0 |
| Now: Pleasing | not scored, not meant to be exact | not scored | about 1,020 cd/m2 | 0 |
| *Goal* | *3 / 5* | *5 / 10* | | |

**What it costs.** Reference is steady because all zones are lit alike: no highlights above 330 cd/m2, and black is not fully black.
Reference zoned has deep black, but is right only for areas of about a quarter of the screen: smaller white areas read 9 to 17 % too dark.

**The same colours before and after** (measured): on 5 greys and 19 colours read in both modes, HDR Normal's 21 / 29 and
29 / 67 become 2.2 / 3.4 and 2.7 / 3.6 in Reference. [Every colour as a dot](calibration.md#which-colours-are-off).

## Backlight

| | Before (Dell) | Now | Checked |
|---|---|---|---|
| Zones | Always follow the picture in HDR | Follow it, or all equal | Measured |
| Speed | HDR Normal takes about a second to reach 93 % of the light | Fast in Reference zoned and Pleasing | Seen; better by eye, not measured |
| Small highlights | Held back | Optional boost | Emulator |
| Detail beside black | The chip can compensate; Dell leaves it off | Optional | Emulator |
| Power and heat limits | Dell's | **Unchanged** | |

## Calibration

| | Before (Dell) | Now | Checked |
|---|---|---|---|
| Correcting HDR | Fixed at the factory; no setting for it in the menu | From a computer with a colorimeter, [on the running monitor](live-calibration.md) | Measured |
| Colour correction | Factory matrix and curves | In the Reference modes, a plain matrix and a [3D table](colour-table.md) instead of the factory matrix and final table | Measured |
| Where it is kept | Factory data in the settings memory (EEPROM) | A separate block in unused flash; the factory data is not touched | Seen |
| SDR | Standard: greys 11 / 19, colours 18 / 39 against Display P3 | Standard is unchanged. The [CAL1 preset](calibration.md#the-cal1-preset) is closer: 2.7 / 8.6 and 4.5 / 12. | Measured |

## Menu and everyday use

The Others page in Dell's firmware, then with version C4. The title, the Firmware row and the new Custom row differ.

**Before**

![Dell's menu titled Dell UltraSharp 27 Monitor, open at Others. The Firmware row reads M2T102, and the last row is Factory Reset](images/others-before.png)

**After**

![The same page titled Custom FW v4 live. The Firmware row reads M2T102 C4, and a new last row reads Custom](images/others-after.png)

**The new Custom page**

![Others, Custom. The third column lists Custom features: On, HDR: Reference zoned, HDR screen, Backlight, Low latency: Off, Test patterns, Status, Live calibration and Back to stock](images/custom-menu.png)

*Drawn by the [emulator](../tools/emulator.md) running the real firmware, with an HDR signal at 3840 x 2160, 60 Hz. Not photographs.*

| HDR modes | Backlight | Signal |
|---|---|---|
| ![List with Stock, Reference, Reference zoned marked on, and Pleasing](images/custom-hdr-list.png) | ![List with Dimming: Auto (on), Response: Auto (Fast), and greyed Highlights, Zones and Heat fallback](images/custom-backlight.png) | ![List of the signal's input, size, rate, colour format, depth and HDR type](images/custom-signal.png) |

The other lists are on the [menu map](menu-map.md#the-custom-menu).

| | Before (Dell) | Now | Checked |
|---|---|---|---|
| Custom page | None | **Others > Custom** | Seen |
| Firmware row | `M2T102` | `M2T102 C4` | Seen |
| Signal details | Resolution and refresh | Also colour format, range, depth, HDR type and link | Seen |
| Status | None | Which copy runs, what is on, hours used | Seen |
| Test patterns | Only Dell's self-test | White, window, colour cycle, self-test | Emulator |
| Low latency | None | Optional. Whether it saves time is not known | Emulator |
| HDMI edges | Some video formats are trimmed | Can be turned off | Emulator |
| Saving choices | Dell's settings are saved | Custom choices are **not** saved; only the HDR mode to start in is | Seen |

## Faults fixed

None of these was provoked on the monitor: the faults and the fixes come from the code and the emulator. More under
[Stock faults](stock-faults.md).

| | Before (Dell) | Now |
|---|---|---|
| One bad stored picture value | The monitor no longer starts | It is put back in range at start-up |
| Broken or out-of-range messages from a computer | Acted on; one leaves wrong colours that survive power-off | Refused |
| Factory reset | Erases CAL1 and CAL2 | Keeps them |
| No signal | Sometimes never goes to standby | The request to sleep is kept |
| FreeSync | Followed at any rate | Only from 49 to 62 Hz |

## Safety

| | Before (Dell) | Now | Checked |
|---|---|---|---|
| Copies of the menu code | | Two. If C4 fails, the plain menu C1 takes over | C1 seen; the change-over in the emulator |
| Way back to stock | | **Exit** after power-on for one start; Custom > Back to stock while running | Exit seen; Back to stock in the emulator |

## Versions of the menu

| Version | On the monitor since | What it added |
|---|---|---|
| C1 | 2026-12-25 | The Custom page, HDR modes, backlight options, fixes, test patterns, status and signal screens. Still there as the spare copy |
| C2 | 2026-12-26 | Live calibration, and trying a 3D table |
| C3 | 2026-12-26 | A 3D table for each Reference mode, calibration stored in flash, a limit of 850 instead of 330 cd/m2 for Reference zoned |
| **C4** | 2026-12-27 | HDR modes in a list, Fast response by itself in Reference zoned, hours used, Dell's USB selection code left alone |

The start-up check, the loader and the menu manager were installed on 2026-12-25, before C1. The calibration was stored on 2026-12-26.

## Built, not installed

Local dimming in SDR, finer brightness steps, a guard against a damaged boot logo, codes to set Response Time and Smart HDR from a
computer, and developer mode. They have run in the emulator only.
