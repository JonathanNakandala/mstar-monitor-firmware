# What the custom firmware and tools can do

Every feature of the custom firmware and tools for the Dell UP2718Q, and how far each has come.

> **As is, at your own risk.** Writing firmware can leave a monitor dead. Getting it back may need a chip programmer (SPI flash
> programmer) and opening the monitor. It has been seen to work on one Dell UP2718Q; no other monitor was tried.
> [Read this first](../safety.md).

Each feature on one Dell UP2718Q, listed once, with how far it has come. Details are behind
the links.

| State | Meaning |
|---|---|
| **On the monitor** | Used on the test monitor and seen to work |
| **Installed, not checked** | In the firmware on the monitor, but only tried in the [emulator](../tools/emulator.md) |
| **Emulator only** | Built and tried in the emulator, not on the monitor |
| **No** | Not available |

> This firmware is an experiment on one monitor, not something to install: see [Custom firmware](custom-firmware.md).

## Picture modes

| Feature | What it gives you | State |
|---|---|---|
| Custom menu | A new page in the monitor's own menu for everything below | On the monitor |
| [HDR Reference](hdr-modes.md#reference) | Accurate HDR up to 330 cd/m2 with a steady backlight | On the monitor, calibrated and measured |
| [HDR Reference zoned](hdr-modes.md#reference-zoned) | Accurate HDR up to about 850 cd/m2 with deep black | On the monitor, calibrated for 25 % patches; one bright grey misses its limit |
| [HDR Pleasing](hdr-modes.md#pleasing) | Bright, lively HDR, not meant to be exact | On the monitor; white and highlights corrected and measured |
| Pleasing's looks | Natural, Lively or Vivid: how much extra brightness to keep | On the monitor. Only Lively was measured after the corrections |
| [HLG](hlg.md) | Reads broadcast HDR correctly | Installed, not checked. No HLG source has been tried |
| HDR tone on stock Vivid | Roll highlights off, or cut them off | Installed, not checked |

## Backlight

| Feature | What it gives you | State |
|---|---|---|
| Dimming: uniform | All zones equal, so the same white reads the same at any size | On the monitor, measured |
| Response: fast | Zones follow moving highlights sooner. Automatic in Reference zoned and Pleasing | On the monitor. Judged better by eye in Reference zoned, not measured |
| Highlights: boost | More light for small bright objects | Installed, not checked |
| [Pixel compensation](../chip/backlight.md#switched-off-by-dell) | Keeps dim detail beside black | Installed, not checked |
| Local dimming in SDR, finer brightness steps | Deeper black in SDR; more levels | Emulator only. The safety check refuses to install them |

## Calibration

| Feature | What it gives you | State |
|---|---|---|
| [Live calibration](live-calibration.md) | A computer and a colorimeter correct the running monitor, without writing flash | On the monitor |
| [3D colour table](colour-table.md) | Corrects each colour by itself. One for each Reference mode | On the monitor, measured |
| [Calibration stored in flash](stored-calibration.md) | The three modes keep their calibration after power-off, without a computer | On the monitor. After a power cycle all three modes looked right (by eye, not measured again) |
| Starting in a chosen HDR mode | The mode is on after every start | Works on the monitor, in Reference. Set in the stored data |

## Everyday use

| Feature | What it gives you | State |
|---|---|---|
| [Signal screen](../chip/inputs.md#the-signal-screen) | Shows what the monitor receives | On the monitor |
| Status screen | Shows which copy runs, which features are on and the hours used | On the monitor |
| Test patterns | White, colours and self-test without a computer | Installed, not checked |
| [Low latency](../chip/low-latency.md) | May save up to one frame of delay, or nothing | Installed, not checked. Delay not measured |
| Overscan off, uniformity correction in HDR | Untrimmed HDMI video; a more even HDR picture | Installed, not checked |
| [Fixes for stock faults](stock-faults.md) | For example, a factory reset keeps CAL1 and CAL2 | Installed, not checked one by one |
| Saving menu choices | Your settings after the next start | No |

## Safety and recovery

| Feature | What it gives you | State |
|---|---|---|
| Fail-safe loader and two copies | A copy that keeps failing is set aside; **Exit** after power-on keeps the monitor stock | On the monitor. Giving up on a bad copy: emulator only |
| Reading and writing flash over USB | Backups and updates with the monitor closed | On the monitor. Each write is read back and compared |
| Continuing or undoing a cut-off write | Finishes or restores what was being written | Simulated chip only for a real write; one unused sector was put back for real |
| Recovery over HDMI | A second way to the flash chip | Whole chip read and one unused sector repaired, on a **working** monitor |
| Recovery of a monitor that does not start | | **Not shown to work** over any cable: [Making flashing safe](../recovery.md) |

## Tools

These work on a computer, without a monitor. Which monitors they cover is under [Features](../features.md).

| Tool | What it does | State |
|---|---|---|
| [Firmware tool](../tools/firmware-tool.md) | Identifies, unpacks, compares, changes and rebuilds firmware files | Works |
| [Emulator](../tools/emulator.md) | Runs the firmware, its menus and messages on your computer | Works; [what it covers](../tools/emulator-coverage.md) |
| [Backlight simulator](../tools/backlight-simulator.md) | Shows what dimming settings would do to a picture | Works; a model, not a measurement |
| [Compiler](../tools/compiler.md) | Turns C into code for the monitor's processor | Works; the custom menu is built with it |
| [Flasher](../tools/firmware-tool.md#the-flasher) | Writes the flash of this one model | Works on one unit; experimental |
