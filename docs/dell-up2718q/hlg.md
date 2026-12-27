# HLG

HDR video codes brightness in one of two ways. **PQ** codes an exact brightness for each signal value, up to 10,000 cd/m2.
**HLG** (hybrid log-gamma), used by broadcasters and many cameras, codes brightness **relative to the screen's peak**: the
lower part of the signal behaves like ordinary SDR video and the upper part is compressed, and the screen adds a final
contrast adjustment that depends on how bright it is. So the same signal value means different light in each coding, and a
screen that decodes one as the other shows a wrong picture.

The words used under "How it is known" are explained under [The chip](../chip/index.md#how-it-is-known).

## What the stock monitor does

| Question | Answer | How it is known |
|---|---|---|
| What does it advertise? | PQ, not HLG | Code; the DisplayPort description was read from the monitor |
| So what will a computer send? | PQ. Many sources refuse to send HLG to a screen that does not advertise it | Inferred, not tried |
| What if a source sends HLG anyway? | With Smart HDR on, the monitor enters HDR mode and decodes it as PQ: shadows too dark, mid-tones and highlights far too bright, then clipped | Code and emulator |

For video played on a computer no change to the monitor is needed: the computer or the player can convert HLG to PQ (general
practice, not tried here). The option below matters for a source that outputs HLG and cannot be told to output PQ.

## The HLG option

It is the **HLG** row under HDR screen in the [Custom menu](../chip/modes.md#custom-menu). It is in the menu on the test
monitor, but **HLG has only run in the emulator**. No HLG source has been connected to the monitor with it.

| Need | Detail |
|---|---|
| Custom features | On. "Back to stock" and Custom features Off turn HLG off |
| Smart HDR | Normal or Vivid. With it off the monitor does no HDR processing |
| Input | Decoding works on any input. The advertisement changes on DisplayPort and mini DisplayPort only |
| After a restart | Off again. It is never saved, and standby loses it too |

### When each part takes effect

* **Decoding** changes within moments of choosing the row, if an HLG signal is on the screen.
* **The advertisement** is part of the monitor's description ([EDID](../chip/inputs.md#what-the-monitor-tells-the-computer))
  and changes only when the monitor loads that description again. Switching Smart HDR off and on does it, as do a change
  of PIP/PBP mode or of the DisplayPort version. The computer then sees the monitor reconnect.
* The **HDMI** descriptions are kept in separate small memories which the option does not write. An HDMI source that only
  sends HLG when it is advertised will therefore not do so.

The [Signal screen](../chip/inputs.md#the-signal-screen) shows `Monitor HDR: HLG` while the monitor is treating the signal
as HLG.

## Checking it

**A Mac alone cannot test it.** In HDR macOS sent this monitor PQ, and it is expected to convert HLG video to PQ first
(general behaviour, not tried here). HLG video on a Mac therefore does not use this option, and does not need it.

| Way | What it shows | State |
|---|---|---|
| A player, camera or set-top box that outputs HLG | The whole path. The Signal screen must say `Monitor HDR: HLG` | Not tried |
| A video output box for the computer that can send HLG | The same, with exact test colours | Not tried |

## How it is built

The stock HDR path starts with a lookup table that turns the signal into light (the [PQ decode](picture-pipelines.md)). The
option puts an HLG curve into that table. Everything after it is left as stock.

```mermaid
flowchart TD
    SRC["Source sends HDR metadata:<br/>coding = HLG"]
    KEEP["Keep the word 'HLG'<br/>(stock can replace the metadata by defaults that say PQ)"]
    LUT["Build the first table with the HLG curve,<br/>for a 1,000 cd/m2 peak"]
    REST["Stock matrix, tone curve, final tables,<br/>backlight"]
    SRC --> KEEP --> LUT --> REST
```

* The curve is the standard HLG one (BT.2100) for a 1,000 cd/m2 screen.
* A source's own brightness figures are ignored for HLG; its colour primaries are used as stock uses them.
* PQ and SDR give the same tables as stock (compared in the emulator).

The values the table hands to the next stage, in cd/m2, read back in the emulator:

| HLG signal | Standard says | With the option | Stock (read as PQ) |
|---|---|---|---|
| 0.10 | 1.1 | 1.1 | 0.3 |
| 0.25 | 9.6 | 9.6 | 5.2 |
| 0.50 | 51 | 51 | 92 |
| 0.75 (reference white) | 203 | 204 | 984 |
| 1.00 | 1,000 | 1,000 | 1,174 (clipped by the preset used) |

These are not screen measurements. The monitor's tone curve comes after the table, for HLG as for PQ, so the panel will not
show these exact levels.

### Dell's own HLG code

The stock program already holds an HLG table and the contrast step that goes with it, in a colour library that came with the chip maker's
software. **It cannot simply be switched on** (code; single functions were run in the emulator):

* nothing in the firmware starts that library;
* its own code treats an HLG input as "not HDR", so it would never choose the HLG table;
* it is a second colour path that uses some of the same hardware switches as the one in use.

So the option keeps the path in use and borrows only the table, which is within 0.5 % of the standard.

## Limits

* **Greys follow the standard; strong colours do not.** The standard applies its last contrast step to brightness, and one
  table per channel can only apply it to each of red, green and blue. Pure red comes out about 1.3 times and pure blue
  about 1.8 times too bright, and mixed colours somewhat too saturated (computed).
* Only the 1,000 cd/m2 form of HLG is built. It does not adapt to the screen's real peak or to the room.
* In the [Reference and Pleasing modes](hdr-modes.md) an HLG source gets the plain HLG curve. The mode's own limit,
  roll-off, look and measured curve act on PQ only, and the calibration was made with PQ (code). Accuracy with HLG is
  unknown.

## Not tried

* Any HLG signal on the real monitor.
* Whether a real source (camera, player, console) starts sending HLG once the monitor advertises it, and what metadata it
  sends.
* What the panel shows.

The code is in `firmware/recipes/hlg_decode/` (the curve) and `firmware/recipes/hdr_tone/` (with the advertisement).
